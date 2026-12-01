"""Classify locally and return only server-authored viewing themes."""

import re

from .hybrid_adapter import CONTACT

UNMAPPED_CONTEXT = "context_unavailable"

CONTEXT_THEMES = {
    "relationship_change": "관계가 달라진 뒤 익숙한 공간이 낯설게 느껴지거나 여러 감정이 공존하는 관점",
    "solitude": "혼자 머무는 시간에 공간의 비어 있는 부분과 존재의 흔적을 살펴보는 관점",
    "new_start": "새로운 시작을 앞두고 기대와 불확실성이 함께 있는 관점",
    "relief": "한동안 이어진 긴장이 끝나고 홀가분해지는 감각을 살펴보는 관점",
    "achievement": "노력 끝에 무언가를 이루고 변화를 실감하는 관점",
    "rest": "피로한 일상에서 잠시 멈추고 차분히 바라보는 관점",
    "direction": "앞으로의 방향을 고민하며 여러 가능성을 차분히 바라보는 관점",
    "color": "작품에 나타난 색의 대비를 살펴보고 싶어요.",
    "brushwork": "작품의 붓터치와 질감을 살펴보고 싶어요.",
    "energy": "밝은 색과 움직임이 주는 활기를 살펴보고 싶어요.",
}

EXPLICIT_PREFERENCES = {
    "편안하게 쉬고 싶어요": "rest",
    "일상에서 벗어나 편안한 시간을 보내고 싶어요": "rest",
    "색의 대비를 보고 싶어요": "color",
    "붓터치를 보고 싶어요": "brushwork",
    "밝고 활기찬 분위기를 느끼고 싶어요": "energy",
    "새로운 시작에 대한 설렘": "new_start",
}

# Each rule combines signals where a standalone word would be ambiguous.
SITUATIONS = (
    ("relationship_change", (r"헤어졌|헤어진|헤어지고|헤어져|이별을?\s*(?:겪|경험|했)|관계.{0,16}(?:달라|멀어|끝났|변했|틀어)",)),
    ("direction", (r"진로|장래|전공|직업|앞으로\s*어떤\s*길", r"고민|선택|결정|모르|막막|망설")),
    ("new_start", (r"새로(?:운|이)|첫\s*(?:출근|등교)|이사|입학|입사|새\s*학기", r"시작|앞두|설레|기대|걱정|긴장|첫\s*(?:출근|등교)")),
    ("relief", (r"끝났|끝나|마쳤|마치고|마무리|끝낸", r"홀가분|후련|안도|한숨\s*돌|속이\s*시원|마음이\s*가벼")),
    ("achievement", (r"해냈|이뤘|이루었|달성했|합격했|완성했",)),
    ("rest", (r"피곤|피로|지쳐|지쳤|버거|소진|쉬고\s*싶|휴식이\s*필요",)),
    ("solitude", (r"외롭|외로|쓸쓸|혼자.{0,22}(?:낯설|남았|보내|있|지내)",)),
)


def generalize_context(text):
    if not text or CONTACT.search(text):
        return None
    text = re.sub(r"\s+", " ", text).strip().rstrip(".!?…")
    if text in EXPLICIT_PREFERENCES:
        return CONTEXT_THEMES[EXPLICIT_PREFERENCES[text]]
    for theme, patterns in SITUATIONS:
        if all(re.search(pattern, text) for pattern in patterns):
            return CONTEXT_THEMES[theme]
    return None


def is_generalized_context(text):
    return text in CONTEXT_THEMES.values()


def context_for_generation(text):
    if text and text.strip():
        return generalize_context(text) or UNMAPPED_CONTEXT
    return None
