from pathlib import Path  # Manipulation de chemins

import cv2  # OpenCV : nettoyage d'image
import pymupdf  # : lecture des PDF
import numpy as np  # Tableaux de pixels (OpenCV travaille avec numpy)
import pytesseract  # Interface Python vers Tesseract
from fastapi import HTTPException  # Erreurs HTTP
from PIL import Image, ImageOps  # Pillow : ouverture et manipulation d'images

from app.config import settings  # Paramètres du projet

if settings.TESSERACT_CMD:  # Si un chemin Tesseract est renseigné dans .env
    pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD  # On indique à pytesseract où trouver tesseract.exe


def charger_image(chemin: Path) -> Image.Image:  # Ouvre une image de façon fiable
    image = Image.open(chemin)  # Ouverture du fichier (on évite cv2.imread : il échoue si le chemin contient des accents)
    image = ImageOps.exif_transpose(image)  # Remet l'image à l'endroit (photos de téléphone)
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):  # Si l'image a de la transparence
        image = image.convert("RGBA")  # On passe en mode avec canal de transparence
        fond = Image.new("RGBA", image.size, "white")  # On crée un fond blanc
        image = Image.alpha_composite(fond, image)  # On pose l'image sur le fond blanc (sinon le transparent devient noir)
    return image.convert("RGB")  # On renvoie une image couleur standard


def pretraiter_image(image: Image.Image) -> Image.Image:  # Nettoie l'image pour aider Tesseract
    gris = np.array(image.convert("L"))  # Niveaux de gris : la couleur ne sert à rien pour lire du texte
    largeur = gris.shape[1]  # Largeur de l'image en pixels
    if largeur < 1600:  # Si l'image est petite (texte trop fin)
        gris = cv2.resize(gris, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)  # On l'agrandit x2
    gris = cv2.medianBlur(gris, 3)  # Léger flou médian : supprime les petits parasites
    _, noir_blanc = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)  # Noir et blanc pur, seuil choisi automatiquement (Otsu)
    return Image.fromarray(noir_blanc)  # On reconvertit en image Pillow


def lire_image_par_ocr(image: Image.Image, doc_id: int, numero_page: int):  # OCR d'une image : renvoie (texte, confiances)
    prepare = pretraiter_image(image)  # Nettoyage de l'image
    settings.DOSSIER_PROCESSED.mkdir(parents=True, exist_ok=True)  # On crée data/processed si besoin
    prepare.save(settings.DOSSIER_PROCESSED / f"doc_{doc_id}_page_{numero_page}.png")  # On garde l'image nettoyée pour pouvoir la regarder en cas de problème

    try:  # On protège l'appel à Tesseract
        data = pytesseract.image_to_data(  # OCR détaillé : mot par mot avec position et confiance
            prepare,  # Image nettoyée
            lang=settings.OCR_LANGUES,  # Langues : fra+eng
            config=f"--psm {settings.OCR_PSM}",  # Mode de lecture
            output_type=pytesseract.Output.DICT,  # Résultat sous forme de dictionnaire
        )
    except pytesseract.TesseractNotFoundError:  # Tesseract introuvable
        raise HTTPException(status_code=500, detail="Tesseract introuvable : vérifie TESSERACT_CMD dans .env.")  # Message clair
    except pytesseract.TesseractError as erreur:  # Autre erreur Tesseract (langue manquante...)
        raise HTTPException(status_code=500, detail=f"Erreur Tesseract : {erreur}")  # Message avec le détail

    lignes = {}  # Dictionnaire : (bloc, paragraphe, ligne) -> liste de mots
    confiances = []  # Liste des confiances de chaque mot
    for i, mot in enumerate(data["text"]):  # On parcourt chaque élément détecté
        mot = mot.strip()  # On enlève les espaces autour
        if not mot:  # Élément vide (séparateur)
            continue  # On l'ignore
        confiance = float(data["conf"][i])  # Confiance de ce mot (0 à 100)
        if confiance >= 0:  # -1 signifie "pas un vrai mot"
            confiances.append(confiance)  # On garde la confiance
        cle = (data["block_num"][i], data["par_num"][i], data["line_num"][i])  # Identifie la ligne du mot
        lignes.setdefault(cle, []).append(mot)  # On range le mot dans sa ligne
    texte = "\n".join(" ".join(mots) for mots in lignes.values())  # On reconstruit le texte : un mot après l'autre, une ligne par ligne
    return texte, confiances  # On renvoie le texte et les confiances


def obtenir_texte(chemin: Path, format_detecte: str, doc_id: int):  # Point d'entrée : renvoie (texte, méthode, confiance)
    if format_detecte == "pdf_natif":  # PDF avec texte sélectionnable
        with pymupdf.open(chemin) as pdf:  # Ouverture du PDF
            texte = "\n".join(page.get_text("text", sort=True) for page in pdf)  # Texte de chaque page, dans l'ordre de lecture
        return texte, "texte_natif", None  # Pas d'OCR donc pas de confiance OCR

    images = []  # Liste des images à lire par OCR
    if format_detecte == "pdf_scanne":  # PDF fait d'images
        with pymupdf.open(chemin) as pdf:  # Ouverture du PDF
            for numero in range(min(len(pdf), settings.MAX_PAGES_OCR)):  # Pour chaque page (limitée à MAX_PAGES_OCR)
                pixmap = pdf[numero].get_pixmap(dpi=settings.OCR_DPI)  # Page convertie en image à 300 dpi
                images.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))  # Conversion en image Pillow
    else:  # Sinon c'est une image JPG ou PNG
        images.append(charger_image(chemin))  # On la charge

    textes, confiances = [], []  # Résultats cumulés sur toutes les pages
    for numero, image in enumerate(images, start=1):  # Pour chaque image (page 1, 2, ...)
        texte, confs = lire_image_par_ocr(image, doc_id, numero)  # OCR de la page
        textes.append(texte)  # On garde le texte
        confiances.extend(confs)  # On garde les confiances
    confiance_moyenne = round(sum(confiances) / len(confiances), 1) if confiances else None  # Moyenne des confiances
    return "\n".join(textes), "ocr", confiance_moyenne  # Texte complet, méthode, confiance