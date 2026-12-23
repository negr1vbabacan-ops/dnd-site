"""Hikâye alanı: ortak sahnede sır korunur, uzun hikâyenin sonu da DM'e ulaşır."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from character_memory import DM_SCOPE, STORY_CONTEXT_LIMIT
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from dm_turn import build_turn
from ollama_dm import make_dm
from story_excerpt import excerpt, public_part

from game_store import GameStore, Scene

ALLEY = Scene("vaelthar", "korvath", "s1", "alley")
FILLER = " ".join(f"Yolculuğun {n}. gününde kumaş pazarında oyalandım." for n in range(1, 60))
LONG = f"Sazlıkta doğdum. {FILLER} Demirci Halvard hâlâ kılıcımı bekliyor. Kız kardeşim Mira limanda kaldı."

ANSWER = {
    'narration': 'Darius gözlerini kısıyor.',
    'intent': 'npc_speech',
    'target_id': 'companion_darius',
    'allow_attack': False,
    'adventure_move': 'none',
}


class PublicPartTests(unittest.TestCase):
    def test_confession_and_its_neighbours_stay_private(self):
        story = "Sazlıkta doğdum. Balıkçıydık. Kardeşimi ben öldürdüm. Bunu kimse bilmiyor. Herkes boğuldu sanıyor. Sonra kuzeye yürüdüm."
        self.assertEqual(public_part(story), "Sazlıkta doğdum. Sonra kuzeye yürüdüm.")

    def test_cues(self):
        for line in (
            "Kimseye söylemediğim bir borcum var.",
            "Gizli bir mühür taşıyorum.",
            "Bunu herkesten sakladım.",
            "Ustamın yüzüğünü çaldım.",
            "Efendime ihanet ettim.",
            "Aslında bir prensim.",
            "Gerçek adım Serin.",
            "Bu benim sırrım.",
            "Doran'ı seviyorum ama ona söyleyemem.",
            "Abim lonca için casusluk yapıyor.",
        ):
            with self.subTest(line):
                self.assertEqual(public_part(line), "")

    def test_ordinary_sentences_survive(self):
        story = "Annem ekmek satardı. Sırtımda eski bir yara var. Kuzeye giden kervana katıldım."
        self.assertEqual(public_part(story), story)

    def test_filler_word_hides_only_its_own_sentence(self):
        self.assertEqual(
            public_part("Köyde büyüdüm. Aslında bir prensim. Ata binmeyi severim."),
            "Köyde büyüdüm. Ata binmeyi severim.",
        )

    def test_brackets_hide_exactly_what_the_player_marked(self):
        self.assertEqual(
            public_part("Köyde büyüdüm. [Halvard'ın oğluyum.] Ata binmeyi severim."),
            "Köyde büyüdüm. Ata binmeyi severim.",
        )
        self.assertNotIn("Halvard", public_part("Köyde büyüdüm. [Halvard'ın oğluyum"))

    def test_same_thing_as_the_secret_field_is_hidden(self):
        story = "Köyde büyüdüm. Borin'in yüzüğü çantamda duruyor. Ata binmeyi severim."
        self.assertEqual(public_part(story, "Borin'in yüzüğünü ben aldım."), "Köyde büyüdüm. Ata binmeyi severim.")


class ExcerptTests(unittest.TestCase):
    def test_short_story_is_untouched(self):
        self.assertEqual(excerpt("Bir.\n\nİki.", 900), "Bir.\n\nİki.")

    def test_long_story_keeps_start_and_end_within_the_limit(self):
        part = excerpt(LONG, STORY_CONTEXT_LIMIT)
        self.assertLessEqual(len(part), STORY_CONTEXT_LIMIT)
        self.assertTrue(part.startswith("Sazlıkta doğdum."))
        self.assertIn("Mira", part)
        self.assertIn("…", part)

    def test_what_is_being_talked_about_comes_from_the_middle(self):
        story = LONG.replace("30. gününde", "30. gününde Orman bekçisi Tolga bana yay verdi,")
        self.assertNotIn("Tolga", excerpt(story, STORY_CONTEXT_LIMIT))
        self.assertIn("Tolga", excerpt(story, STORY_CONTEXT_LIMIT, "Yayı bana Tolga verdi"))

    def test_text_without_punctuation_is_still_cut(self):
        for story in ("kelime " * 800, "a" * 6000):
            self.assertLessEqual(len(excerpt(story, 900)), 900)


class PromptTests(unittest.TestCase):
    """Sahte modele gerçekten giden istem."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = GameStore(Path(directory.name) / "game.sqlite", roll_d20=lambda: 12)
        self.store.create_scene(
            ALLEY,
            visible_to=("onur", "guest"),
            active_player="onur",
            hp=8,
            armor_class=12,
            attack_modifier=2,
            damage_on_hit=3,
        )

    def prompt(self, action="Etrafa bakıyorum."):
        """(modele giden mesajlar, tur). Model sahtedir; ağ isteği yoktur."""
        sent = []

        def chat(payload):
            sent.append(payload["messages"])
            return {"message": {"content": json.dumps(ANSWER)}}

        turn = build_turn(self.store, ALLEY, "onur", action)
        make_dm("sahte", chat)(turn)
        self.assertTrue(sent)
        return sent[0], turn

    def test_shared_scene_prompt_has_the_ending_but_not_the_secret(self):
        self.store.characters.save_backstory(
            ALLEY,
            "onur",
            story=LONG + " Köprüyü ben çökerttim, bunu kimse bilmiyor. Gece yürüdüm. Şimdi eve dönmek istiyorum.",
            traits={"flaw": "Kimseye söylemem ama karanlıktan korkarım.", "look": "Uzun boylu."},
        )
        messages, turn = self.prompt()
        text = str(messages)
        self.assertIn("eve dönmek istiyorum", text)
        self.assertIn("Uzun boylu", text)
        self.assertNotIn("çökerttim", text)
        self.assertNotIn("karanlıktan", text)
        self.assertLessEqual(len(turn.character_memory["current_character"]["story"]), STORY_CONTEXT_LIMIT)

    def test_alone_the_dm_sees_it(self):
        self.store.characters.save_backstory(
            ALLEY, "onur", story="Köyde büyüdüm. Köprüyü ben çökerttim, kimse bilmiyor."
        )
        alone = self.store.characters.dm_context(ALLEY, "onur", ("onur",))
        shared = self.store.characters.dm_context(ALLEY, "onur", ("onur", "guest"))
        self.assertIn("çökerttim", alone["current_character"]["story"])
        self.assertNotIn("çökerttim", str(shared))

    def test_groq_prompt_stays_under_its_limit(self):
        self.store.characters.save_backstory(ALLEY, "onur", story=LONG)
        messages, _ = self.prompt()
        self.assertLessEqual(sum(len(item["content"]) for item in _groq_messages(messages)), GROQ_PROMPT_CHARS)

    def test_scope_did_not_grow(self):
        self.assertLessEqual(len(DM_SCOPE), 1487)


if __name__ == "__main__":
    unittest.main()
