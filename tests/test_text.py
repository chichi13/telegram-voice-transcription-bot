from dataclasses import dataclass

from app.utils.text import PARAGRAPH_MAX_LENGTH, build_text, split_message


@dataclass
class Segment:
    start: float
    end: float
    text: str


def segments(*texts, gap=0.2):
    """Consecutive segments of 2 seconds separated by `gap` seconds."""
    result, clock = [], 0.0
    for text in texts:
        result.append(Segment(clock, clock + 2.0, text))
        clock += 2.0 + gap
    return result


class TestBuildText:
    def test_joins_segments_with_single_spaces(self):
        text = build_text(segments(" Salut, ça va ?", " Oui, très bien."))
        assert text == "Salut, ça va ? Oui, très bien."

    def test_keeps_french_typography(self):
        # The previous post-processing removed the space before ? and !,
        # and broke decimals, ellipses and domain names.
        source = " Ça coûte 3,5 euros... Tu es sûr ? Va voir sur exemple.com !"
        assert build_text(segments(source)) == source.strip()

    def test_capitalizes_first_letter(self):
        assert build_text(segments(" bonjour à tous.")) == "Bonjour à tous."

    def test_empty_when_no_speech(self):
        assert build_text([]) == ""
        assert build_text(segments("  ")) == ""

    def test_new_paragraph_after_a_pause_between_sentences(self):
        parts = [
            Segment(0.0, 2.0, " Premier sujet."),
            Segment(4.5, 6.0, " Deuxième sujet."),
        ]
        assert build_text(parts) == "Premier sujet.\n\nDeuxième sujet."

    def test_no_paragraph_when_pausing_mid_sentence(self):
        parts = [
            Segment(0.0, 2.0, " Je voulais te dire que"),
            Segment(5.0, 6.0, " c'est d'accord."),
        ]
        assert build_text(parts) == "Je voulais te dire que c'est d'accord."

    def test_long_speech_without_pauses_is_still_split_in_paragraphs(self):
        sentence = " Voici une phrase de longueur moyenne, dite sans la moindre pause."
        paragraphs = build_text(segments(*[sentence] * 30, gap=0.0)).split("\n\n")
        assert len(paragraphs) > 1
        assert all(len(p) < 2 * PARAGRAPH_MAX_LENGTH for p in paragraphs)
        assert all(p.endswith(".") for p in paragraphs)

    def test_drops_known_whisper_hallucinations(self):
        parts = segments(
            " On se voit demain.",
            " Sous-titres réalisés par la communauté d'Amara.org",
            " Sous-titrage ST' 501",
            " Merci d'avoir regardé cette vidéo !",
        )
        assert build_text(parts) == "On se voit demain."

    def test_keeps_real_speech_that_mentions_subtitles(self):
        source = " Il faudrait ajouter le sous-titrage sur la vidéo."
        assert build_text(segments(source)) == source.strip()

    def test_keeps_real_thanks(self):
        source = " Merci d'avoir regardé cette vidéo, je t'envoie mon avis demain."
        assert build_text(segments(source, " Merci.")) == source.strip() + " Merci."


class TestSplitMessage:
    def test_short_text_is_not_split(self):
        assert split_message("Bonjour.", limit=100) == ["Bonjour."]

    def test_empty_text(self):
        assert split_message("", limit=100) == []

    def test_every_chunk_fits_and_nothing_is_lost(self):
        text = " ".join(f"Phrase numéro {i}." for i in range(600))
        chunks = split_message(text, limit=1000)
        assert len(chunks) > 1
        assert all(len(chunk) <= 1000 for chunk in chunks)
        assert " ".join(chunks) == text

    def test_prefers_paragraph_boundaries(self):
        first, second = "A" * 60 + ".", "B" * 60 + "."
        assert split_message(f"{first}\n\n{second}", limit=100) == [first, second]

    def test_cuts_at_sentence_end(self):
        text = "Une phrase courte. " + "mot " * 30
        chunks = split_message(text.strip(), limit=60)
        assert chunks[0] == "Une phrase courte."

    def test_text_without_any_space_is_still_split(self):
        chunks = split_message("x" * 250, limit=100)
        assert [len(chunk) for chunk in chunks] == [100, 100, 50]
