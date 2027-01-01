"""Room API request models (pydantic). room_app.py'dan ayrıldı; davranış aynı, yalnız taşındı."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from srd52 import SKILLS


class Join(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=128)


class LobbyReady(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ready: bool


class LobbyPrivate(BaseModel):
    """A seat's own table-safety notes (lines & veils). Seen by that seat and the DM."""

    model_config = ConfigDict(extra="forbid")
    lines: str | None = Field(default=None, max_length=300)
    veils: str | None = Field(default=None, max_length=300)


class LobbyNpcBond(BaseModel):
    """LB34: a public NPC, another character at the table (``seat:<id>``) or a person the
    player names (``custom``). The relation (``kind``) is the player's own words."""

    model_config = ConfigDict(extra="forbid")
    npc: str = Field(min_length=1, max_length=40)
    kind: str = Field(min_length=1, max_length=40)
    text: str = Field(max_length=240)
    name: str | None = Field(default=None, max_length=40)
    quest: str | None = Field(default=None, max_length=240)


class LobbyTraits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    look: str | None = Field(default=None, max_length=300)
    personality: str | None = Field(default=None, max_length=300)
    ideal: str | None = Field(default=None, max_length=200)
    flaw: str | None = Field(default=None, max_length=200)
    #: Beş kısa soru (backstory.ANSWERS): nereden geldin, kimi seversin, ne yarım kaldı, neden birlikte, neye dokunulmasın.
    origin: str | None = Field(default=None, max_length=200)
    joy: str | None = Field(default=None, max_length=200)
    unfinished: str | None = Field(default=None, max_length=200)
    together: str | None = Field(default=None, max_length=200)
    hands_off: str | None = Field(default=None, max_length=200)


class LobbyCharacter(BaseModel):
    """Session 0 character package. Hook, secret and NPC bond: that seat and the DM only."""

    model_config = ConfigDict(extra="forbid")
    hook: str | None = Field(default=None, max_length=240)
    secret: str | None = Field(default=None, max_length=240)
    npc_bond: LobbyNpcBond | None = None
    #: LB33: the long backstory and personality notes (None keeps what is saved).
    story: str | None = Field(default=None, max_length=6000)
    traits: LobbyTraits | None = None


class LobbyIdeas(BaseModel):
    """LB48: hikâyeye göre öneri isteği. Taslak kaydedilmez; öneriler yalnız isteyen oyuncuya döner."""

    model_config = ConfigDict(extra="forbid")
    story: str = Field(default="", max_length=7000)
    about: str = Field(default="", max_length=300)
    field: Literal["hook", "secret", "personality", "ideal", "flaw", "bond"] | None = None
    seen: list[Annotated[str, Field(max_length=300)]] = Field(default_factory=list, max_length=60)


class SurveyScores(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mechanics: int = Field(ge=1, le=5)
    world: int = Field(ge=1, le=5)
    continuity: int = Field(ge=1, le=5)
    agency: int = Field(ge=1, le=5)
    narration: int = Field(ge=1, le=5)
    pacing: int = Field(ge=1, le=5)
    recovery: int = Field(ge=1, le=5)


class SurveyAnswer(BaseModel):
    """Oturum sonu anketi (YH13 + B6). Yalnız sunucu kaydına gider; masaya açılmaz."""

    model_config = ConfigDict(extra="forbid")
    scores: SurveyScores
    come_back: Literal["yes", "maybe", "no"]
    favorite_moment: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=400)


class LobbyBond(BaseModel):
    """Bond round answer: ``asker`` asked this seat ``question``; open to the table (P3)."""

    model_config = ConfigDict(extra="forbid")
    asker: str = Field(min_length=1, max_length=40)
    question: int = Field(ge=0, le=3)
    answer: str = Field(min_length=1, max_length=240)


class Downtime(BaseModel):
    """DX15 downtime between sessions (LB31, LB32)."""

    model_config = ConfigDict(extra="forbid")
    activity: Literal["pursue_hook", "work", "research", "bond", "recover"]
    npc: str | None = Field(default=None, max_length=40)


class DmClock(BaseModel):
    """DM screen: set, tick, roll back (intervene) or clear a seat's personal clock."""

    model_config = ConfigDict(extra="forbid")
    seat: str = Field(min_length=1, max_length=40)
    op: Literal["set", "tick", "intervene", "clear"]
    name: str | None = Field(default=None, max_length=60)
    detail: str | None = Field(default=None, max_length=240)


class Attack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(min_length=1, max_length=80)


class AdventureCheck(Attack):
    action_id: int = Field(gt=0)


class EncounterStart(Attack):
    distance: int = Field(default=5, ge=5, le=120)


class CombatInput(Attack):
    action: Literal[
        "attack",
        "fire_bolt",
        "cure_wounds",
        "potion",
        "dodge",
        "disengage",
        "retreat",
        "rage",
        "reckless",
        "martial_arts",
        "flurry",
        "sacred_weapon",
        "scorching_ray",
        "shatter",
        "cure_wounds_2",
        "eldritch_blast",
        "divine_smite",
        "action_surge",
        "second_wind",
        "lay_on_hands",
        "hunters_mark",
        "bardic_inspiration",
        "divine_spark",
        "preserve_life",
        "wild_shape",
        "innate_sorcery",
        "quickened_spell",
        "steady_aim",
        "magic_missile",
        "guiding_bolt",
        "thunderwave",
        "help",
        "shove",
        "breath_weapon",
        "stand",
        "move",
        "death_save",
        "end",
    ]
    target: Literal["onur", "guest", "p3", "p4"] | None = None
    feet: int | None = Field(default=None, ge=-30, le=30)


class JournalCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    panel: Literal["dm", "player"]
    op: str = Field(default="read", max_length=20)
    key: str = Field(default="", max_length=64)
    value: str = Field(default="", max_length=1000)
    version: int = -1
    fields: dict[str, str] = Field(default_factory=dict, max_length=8)


class TurnSkip(Attack):
    """The turn the host saw: a click that arrives after it moved on skips nobody."""

    player: Literal["onur", "guest", "p3", "p4"]
    round: int = Field(ge=1)


class CheckOffer(Attack):
    impossible: bool = False
    player: Literal["onur", "guest", "p3", "p4"]
    ability: Literal["str", "dex", "con", "int", "wis", "cha"]
    dc: int = Field(ge=5, le=30)
    proficient: bool = False
    #: SRD 5.2.1 skill; on a created sheet the sheet decides proficiency.
    skill: Literal[tuple(SKILLS)] | None = None
    #: Saving throw: on a created sheet the class's saves decide proficiency.
    save: bool = False
    advantage: bool = False
    disadvantage: bool = False
    stakes: str = Field(min_length=1, max_length=240)
    success: str = Field(min_length=1, max_length=240)
    failure: str = Field(min_length=1, max_length=240)


class WorldAdvance(Attack):
    minutes: int = Field(ge=1, le=120)


class Utterance(Attack):
    text: str = Field(min_length=1, max_length=400)
    alternatives: list[Annotated[str, Field(max_length=400)]] = Field(default_factory=list, max_length=3)
    channel: Literal["character", "table"] = "character"
    final: bool = True


class TableMessage(Attack):
    roll_target: str | None = Field(default=None, max_length=120)
    roll_goal: str | None = Field(default=None, max_length=120)
    local: bool = False
    text: str = Field(min_length=1, max_length=600)
    spoken: bool = False
    channel: Literal["character", "table"] = "character"
    alternatives: list[Annotated[str, Field(min_length=1, max_length=400)]] = Field(default_factory=list, max_length=3)


class MemorySubject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["player", "npc", "location", "event", "relationship"]
    id: str = Field(min_length=1, max_length=96)


class RelationshipInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    npc_id: str = Field(min_length=1, max_length=64)
    player_id: Literal["onur", "guest"]
    change: Literal["trust", "strain", "boundary", "repair"]


class MemoryInput(Attack):
    level: int = Field(ge=0, le=5)
    kind: Literal["fact", "rumor", "belief", "false"]
    content: str = Field(min_length=1, max_length=1000)
    subjects: list[MemorySubject] = Field(default_factory=list, max_length=20)
    audience: list[str] | None = Field(default_factory=list, max_length=20)
    known_by: list[str] | None = Field(default_factory=list, max_length=20)
    canon_key: str | None = Field(default=None, max_length=96)
    event_key: str | None = Field(default=None, max_length=96)
    world_shared: bool = False
    relationship: RelationshipInput | None = None


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=80)


class SavedWorld(BaseModel):
    """One table of this browser's own list."""

    model_config = ConfigDict(extra="forbid")
    world: Annotated[str, Field(min_length=1, max_length=64)]


class SavedWorlds(BaseModel):
    """Seat codes an older version of the page kept in the browser."""

    model_config = ConfigDict(extra="forbid")
    codes: list[Annotated[str, Field(min_length=1, max_length=128)]] = Field(default_factory=list, max_length=20)
