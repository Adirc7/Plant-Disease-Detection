"""Readable names, short descriptions and basic care tips for PlantVillage classes.

Covers all 38 PlantVillage classes, so the app works with the current 15-class
model and with the planned 38-class model. Labels are matched after
normalisation (lowercase, letters/digits only), so different spellings such as
"Tomato__Tomato_YellowLeaf__Curl_Virus" and "Tomato___Tomato_Yellow_Leaf_Curl_Virus"
resolve to the same entry.

General educational information only - not professional agricultural advice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HEALTHY_TIPS = [
    "Keep watering at the base of the plant and avoid wetting the leaves.",
    "Check leaves (top and underside) weekly so problems are caught early.",
    "Leave space between plants for airflow and remove fallen debris.",
]


@dataclass(frozen=True)
class DiseaseInfo:
    crop: str
    disease: str  # "Healthy" for healthy classes
    is_healthy: bool
    cause: str = ""
    description: str = ""
    tips: list[str] = field(default_factory=list)
    is_leaf: bool = True  # False for an optional "not a leaf / other" class

    @property
    def display_name(self) -> str:
        return f"{self.crop} — {self.disease}" if self.is_leaf else self.disease


def normalize(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.lower())


def _healthy(crop: str) -> DiseaseInfo:
    return DiseaseInfo(
        crop=crop,
        disease="Healthy",
        is_healthy=True,
        description=f"No signs of disease were detected on this {crop.lower()} leaf.",
        tips=HEALTHY_TIPS,
    )


_ENTRIES: dict[str, DiseaseInfo] = {
    # ---------------- Apple ----------------
    "Apple___Apple_scab": DiseaseInfo(
        "Apple", "Apple scab", False, "Fungus (Venturia inaequalis)",
        "Olive-green to brown, velvety spots on leaves; fruit gets dark, corky scabs. Worst in cool, wet springs.",
        ["Rake up and destroy fallen leaves in autumn.", "Prune to open the canopy and improve airflow.",
         "Plant scab-resistant varieties; use a fungicide in spring if locally recommended."]),
    "Apple___Black_rot": DiseaseInfo(
        "Apple", "Black rot", False, "Fungus (Botryosphaeria obtusa)",
        "'Frog-eye' leaf spots with purple edges and brown centres; fruit rots and branches can get cankers.",
        ["Prune out dead wood and cankers.", "Remove shrivelled (mummified) fruit from the tree and ground.",
         "Apply fungicide during the growing season if the problem is severe."]),
    "Apple___Cedar_apple_rust": DiseaseInfo(
        "Apple", "Cedar apple rust", False, "Fungus (Gymnosporangium juniperi-virginianae)",
        "Bright yellow-orange spots on leaves. The fungus alternates between apple trees and nearby juniper/cedar.",
        ["Remove nearby juniper/cedar galls or trees where practical.", "Grow rust-resistant apple varieties.",
         "Use a protective fungicide around bloom if locally recommended."]),
    "Apple___healthy": _healthy("Apple"),
    # ---------------- Blueberry ----------------
    "Blueberry___healthy": _healthy("Blueberry"),
    # ---------------- Cherry ----------------
    "Cherry_(including_sour)___Powdery_mildew": DiseaseInfo(
        "Cherry", "Powdery mildew", False, "Fungus (Podosphaera clandestina)",
        "White, powdery patches on young leaves; leaves may curl or pucker.",
        ["Prune for good airflow and sunlight.", "Avoid too much nitrogen fertiliser.",
         "Remove infected shoots; sulfur-based sprays can help."]),
    "Cherry_(including_sour)___healthy": _healthy("Cherry"),
    # ---------------- Corn ----------------
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot": DiseaseInfo(
        "Corn (maize)", "Gray leaf spot", False, "Fungus (Cercospora zeae-maydis)",
        "Long, rectangular grey-tan lesions that run between the leaf veins.",
        ["Rotate with non-corn crops.", "Bury or remove infected crop residue.",
         "Use resistant hybrids; fungicide only if severe."]),
    "Corn_(maize)___Common_rust_": DiseaseInfo(
        "Corn (maize)", "Common rust", False, "Fungus (Puccinia sorghi)",
        "Small, cinnamon-brown powdery pustules on both sides of the leaf.",
        ["Plant resistant hybrids.", "Usually minor; apply fungicide early only if infection is heavy."]),
    "Corn_(maize)___Northern_Leaf_Blight": DiseaseInfo(
        "Corn (maize)", "Northern leaf blight", False, "Fungus (Exserohilum turcicum)",
        "Long, cigar-shaped grey-green to tan lesions on the leaves.",
        ["Use resistant hybrids.", "Rotate crops and manage residue.", "Fungicide if lesions appear early on many plants."]),
    "Corn_(maize)___healthy": _healthy("Corn (maize)"),
    # ---------------- Grape ----------------
    "Grape___Black_rot": DiseaseInfo(
        "Grape", "Black rot", False, "Fungus (Guignardia bidwellii)",
        "Tan leaf spots with dark borders; berries shrivel into hard black 'mummies'.",
        ["Remove mummified berries and infected leaves.", "Prune for airflow.",
         "Start protective fungicide sprays early in the season if locally recommended."]),
    "Grape___Esca_(Black_Measles)": DiseaseInfo(
        "Grape", "Esca (black measles)", False, "Complex of wood-decay fungi",
        "'Tiger-stripe' yellow/brown bands between leaf veins; berries may get dark spots. Affects the vine's wood.",
        ["Cut out and destroy infected wood.", "Protect large pruning wounds.", "Replace dead or badly affected vines."]),
    "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)": DiseaseInfo(
        "Grape", "Leaf blight (Isariopsis leaf spot)", False, "Fungus (Pseudocercospora vitis)",
        "Irregular dark-brown spots on leaves; badly affected leaves dry out and drop.",
        ["Remove infected leaves.", "Improve airflow through the canopy.", "Apply fungicide if it spreads."]),
    "Grape___healthy": _healthy("Grape"),
    # ---------------- Orange ----------------
    "Orange___Haunglongbing_(Citrus_greening)": DiseaseInfo(
        "Orange (citrus)", "Huanglongbing (citrus greening)", False,
        "Bacterium (Candidatus Liberibacter) spread by the Asian citrus psyllid",
        "Blotchy, uneven yellowing of leaves; small, lopsided, bitter fruit. There is no cure.",
        ["Control psyllid insects.", "Remove infected trees to protect healthy ones.",
         "Buy certified disease-free plants and report suspected cases to local agriculture officials."]),
    # ---------------- Peach ----------------
    "Peach___Bacterial_spot": DiseaseInfo(
        "Peach", "Bacterial spot", False, "Bacterium (Xanthomonas arboricola pv. pruni)",
        "Small angular water-soaked spots that turn purple-brown; centres may fall out leaving holes.",
        ["Plant resistant varieties.", "Avoid excess nitrogen.", "Copper sprays at leaf fall / early spring where recommended."]),
    "Peach___healthy": _healthy("Peach"),
    # ---------------- Pepper ----------------
    "Pepper,_bell___Bacterial_spot": DiseaseInfo(
        "Pepper (bell)", "Bacterial spot", False, "Bacteria (Xanthomonas species)",
        "Small water-soaked spots that turn brown, often with a yellow halo; leaves may drop.",
        ["Use disease-free seed and transplants.", "Water at the base; avoid overhead watering.",
         "Rotate crops for 2-3 years; copper sprays can slow spread."]),
    "Pepper,_bell___healthy": _healthy("Pepper (bell)"),
    # ---------------- Potato ----------------
    "Potato___Early_blight": DiseaseInfo(
        "Potato", "Early blight", False, "Fungus (Alternaria solani)",
        "Brown spots with rings like a target, usually on older, lower leaves first; leaves turn yellow.",
        ["Remove infected lower leaves.", "Rotate crops and keep plants well fed.",
         "Use a fungicide (e.g. chlorothalonil or mancozeb) if locally recommended."]),
    "Potato___Late_blight": DiseaseInfo(
        "Potato", "Late blight", False, "Water mould (Phytophthora infestans)",
        "Dark, water-soaked patches that spread fast; white fuzzy growth under the leaf in damp weather.",
        ["Remove and destroy infected plants (do not compost).", "Keep leaves dry and use certified seed potatoes.",
         "Protective fungicides help in wet weather; act quickly - it spreads in days."]),
    "Potato___healthy": _healthy("Potato"),
    # ---------------- Raspberry / Soybean ----------------
    "Raspberry___healthy": _healthy("Raspberry"),
    "Soybean___healthy": _healthy("Soybean"),
    # ---------------- Squash ----------------
    "Squash___Powdery_mildew": DiseaseInfo(
        "Squash", "Powdery mildew", False, "Fungi (Podosphaera xanthii and others)",
        "White powdery spots that spread over the leaf surface; leaves yellow and die early.",
        ["Grow resistant varieties in full sun with good spacing.", "Remove badly infected leaves.",
         "Sulfur, potassium bicarbonate or neem sprays can help."]),
    # ---------------- Strawberry ----------------
    "Strawberry___Leaf_scorch": DiseaseInfo(
        "Strawberry", "Leaf scorch", False, "Fungus (Diplocarpon earlianum)",
        "Many small purple spots; leaf edges dry out and look scorched.",
        ["Remove old infected leaves.", "Avoid overhead watering.", "Renew beds regularly and use resistant varieties."]),
    "Strawberry___healthy": _healthy("Strawberry"),
    # ---------------- Tomato ----------------
    "Tomato___Bacterial_spot": DiseaseInfo(
        "Tomato", "Bacterial spot", False, "Bacteria (Xanthomonas species)",
        "Small dark, greasy-looking spots on leaves, sometimes with a yellow halo; fruit can get scabby spots.",
        ["Use disease-free seed and transplants.", "Avoid overhead watering and working with wet plants.",
         "Rotate crops; copper sprays can slow spread."]),
    "Tomato___Early_blight": DiseaseInfo(
        "Tomato", "Early blight", False, "Fungus (Alternaria species)",
        "Brown spots with target-like rings on older leaves, which then turn yellow.",
        ["Remove lower infected leaves and mulch the soil.", "Stake and prune for airflow.",
         "Rotate crops; fungicide if it keeps spreading."]),
    "Tomato___Late_blight": DiseaseInfo(
        "Tomato", "Late blight", False, "Water mould (Phytophthora infestans)",
        "Large grey-green to brown greasy patches, white mould underneath in humid weather; fruit gets firm brown rot.",
        ["Remove and destroy infected plants.", "Keep foliage dry.", "Use protective fungicides in wet weather."]),
    "Tomato___Leaf_Mold": DiseaseInfo(
        "Tomato", "Leaf mold", False, "Fungus (Passalora fulva)",
        "Pale yellow spots on top of the leaf with olive-green, velvety mould underneath. Common in humid greenhouses.",
        ["Lower humidity and ventilate.", "Space plants and remove infected leaves.", "Choose resistant varieties."]),
    "Tomato___Septoria_leaf_spot": DiseaseInfo(
        "Tomato", "Septoria leaf spot", False, "Fungus (Septoria lycopersici)",
        "Many small round spots with dark borders and grey centres, starting on lower leaves.",
        ["Remove infected lower leaves.", "Mulch and avoid overhead watering.", "Rotate crops; fungicide if severe."]),
    "Tomato___Spider_mites Two-spotted_spider_mite": DiseaseInfo(
        "Tomato", "Spider mites (two-spotted)", False, "Pest (Tetranychus urticae), not a disease",
        "Tiny yellow speckles, bronzing and fine webbing under leaves. Worse in hot, dry weather.",
        ["Spray water on the undersides of leaves.", "Use insecticidal soap or horticultural oil.",
         "Encourage predatory mites; avoid broad-spectrum insecticides."]),
    "Tomato___Target_Spot": DiseaseInfo(
        "Tomato", "Target spot", False, "Fungus (Corynespora cassiicola)",
        "Brown spots with rings and lighter centres that may crack.",
        ["Improve airflow and remove lower leaves.", "Clear plant debris.", "Avoid overhead watering; fungicide if needed."]),
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus": DiseaseInfo(
        "Tomato", "Yellow leaf curl virus", False, "Virus (TYLCV) spread by whiteflies",
        "Leaves curl upward with yellow edges, stay small; plants are stunted. No cure.",
        ["Control whiteflies (yellow sticky traps, insect netting).", "Remove infected plants.",
         "Plant resistant varieties."]),
    "Tomato___Tomato_mosaic_virus": DiseaseInfo(
        "Tomato", "Mosaic virus", False, "Virus (ToMV) spread by touch, tools and seed",
        "Light and dark green mottled 'mosaic' pattern; leaves may be distorted. No cure.",
        ["Remove infected plants.", "Disinfect tools and wash hands after handling plants.",
         "Use resistant varieties and clean seed."]),
    "Tomato___healthy": _healthy("Tomato"),
}

# Optional extra class for models trained with non-leaf images (see training/Train_38_classes_Colab.ipynb).
# Several spellings are accepted, e.g. "Background_without_leaves" from the augmented PlantVillage dataset.
NOT_LEAF_INFO = DiseaseInfo(
    crop="Other", disease="Not a leaf / unsupported plant", is_healthy=False, is_leaf=False,
    description="This image does not look like a leaf of a plant the model knows.",
    tips=["Take a close-up photo of one leaf, filling most of the picture.",
          "Use a plain background and good light.",
          "Check that the plant is in the list of supported plants."])
NOT_LEAF_LABELS = ("Not_a_leaf", "Other", "Background_without_leaves")

_BY_KEY: dict[str, DiseaseInfo] = {normalize(k): v for k, v in _ENTRIES.items()}
_BY_KEY.update({normalize(k): NOT_LEAF_INFO for k in NOT_LEAF_LABELS})
KNOWN_LABELS: list[str] = list(_ENTRIES)


def _fallback(label: str) -> DiseaseInfo:
    """Best-effort info for a label that is not in the table."""
    parts = [p for p in re.split(r"_+", label) if p]
    crop = parts[0].replace(",", "").title() if parts else label
    disease = " ".join(parts[1:]).strip() or label
    healthy = "healthy" in label.lower()
    return DiseaseInfo(
        crop=crop,
        disease="Healthy" if healthy else disease.capitalize(),
        is_healthy=healthy,
        description="" if not healthy else f"No signs of disease were detected on this {crop.lower()} leaf.",
        tips=HEALTHY_TIPS if healthy else [],
    )


def get_info(label: str) -> DiseaseInfo:
    return _BY_KEY.get(normalize(label)) or _fallback(label)


def is_known(label: str) -> bool:
    return normalize(label) in _BY_KEY
