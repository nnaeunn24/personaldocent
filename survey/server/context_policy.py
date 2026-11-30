"""Server-authored phrases permitted in external generation requests."""

CONTEXT_CATEGORIES = {
    "편안하게 쉬고 싶어요": "색과 구도에서 고요하고 편안한 느낌을 살펴보고 싶어요.",
    "일상에서 벗어나 편안한 시간을 보내고 싶어요": "색과 구도에서 고요하고 편안한 느낌을 살펴보고 싶어요.",
    "색의 대비를 보고 싶어요": "작품에 나타난 색의 대비를 살펴보고 싶어요.",
    "붓터치를 보고 싶어요": "작품의 붓터치와 질감을 살펴보고 싶어요.",
    "밝고 활기찬 분위기를 느끼고 싶어요": "밝은 색과 움직임이 주는 활기를 살펴보고 싶어요.",
    "새로운 시작에 대한 설렘": "색과 구도에서 새로운 시작을 떠올리게 하는 요소를 살펴보고 싶어요.",
}


def generalize_context(text):
    return CONTEXT_CATEGORIES.get(text.strip().rstrip(".")) if text else None


def is_generalized_context(text):
    return text in CONTEXT_CATEGORIES.values()
