import re

# Telegram refuses messages above 4096 characters; emojis count double there
TELEGRAM_MAX_LENGTH = 4000

# A new paragraph starts at the end of a sentence, after a silence this long...
PARAGRAPH_PAUSE_SECONDS = 1.5
# ...or once the paragraph is this long: people who speak without pausing
# would otherwise get a single block of text
PARAGRAPH_MAX_LENGTH = 600

SENTENCE_END = (".", "!", "?", "…")

# Subtitle credits and video sign-offs that Whisper invents on silence or
# noise, mostly at the end. A segment is dropped only when it is nothing but
# one of these.
HALLUCINATIONS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"sous-titres (réalisés|faits) par .*",
        r"sous-titrage (st' ?501|société radio-canada).*",
        r".*amara\.org.*",
        r".*soustitreur\.com.*",
        r"merci d['’]avoir regardé (cette|la) vidéo\W*",
        r"à bientôt pour une (nouvelle|prochaine) vidéo\W*",
    )
]


def is_hallucination(text: str) -> bool:
    return any(pattern.fullmatch(text) for pattern in HALLUCINATIONS)


def build_text(segments) -> str:
    """Assembles the transcribed segments into a readable text."""
    paragraphs, current, previous_end = [], [], None

    for segment in segments:
        text = re.sub(r"\s+", " ", segment.text).strip()
        if not text or is_hallucination(text):
            continue
        paused = (
            previous_end is not None
            and segment.start - previous_end >= PARAGRAPH_PAUSE_SECONDS
        )
        too_long = sum(len(part) for part in current) >= PARAGRAPH_MAX_LENGTH
        if current and current[-1].endswith(SENTENCE_END) and (paused or too_long):
            paragraphs.append(" ".join(current))
            current = []
        current.append(text)
        previous_end = segment.end

    if current:
        paragraphs.append(" ".join(current))

    text = "\n\n".join(paragraphs)
    return text[:1].upper() + text[1:]


def split_message(text: str, limit: int = TELEGRAM_MAX_LENGTH) -> list[str]:
    """Splits a text into messages of at most `limit` characters, cutting
    at the end of a paragraph if possible, else of a sentence, else of a word."""
    chunks = []
    text = text.strip()

    while len(text) > limit:
        window = text[: limit + 1]
        cut = window.rfind("\n\n")
        if cut < limit // 2:  # no paragraph break, or one too early to be worth it
            ends = [window.rfind(mark + " ") for mark in SENTENCE_END]
            cut = max(ends) + 1 if max(ends) >= 0 else window.rfind(" ")
        if cut <= 0:
            cut = limit  # a single word longer than the limit
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()

    if text:
        chunks.append(text)
    return chunks
