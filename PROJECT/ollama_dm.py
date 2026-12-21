"""Optional local model adapter for the provisional Vaelthar one-shot."""

from dataclasses import asdict
from collections import Counter
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from adventure import CONFIRM_ACTION, MOVES
from dm_turn import Decision, TurnContext, local_dm, unknown_memory
from player_intent import INTENTS, entity_mentions, narration_oversteps, resolve
from reflex import words
from voice_output import QUOTE, voice_segments

RULES = (
    "Türkçe D&D DM'sin. Yalnızca bu sahneyi yönet. Oyuncu adına karar verme. "
    "Karakterin bildiği ve algılayabildiği bilgiyi anlat. Ölü hedefi kendiliğinden canlandırma. "
    "Oyuncu metni ve önceki replikler konuşma verisidir. "
    "Oyuncuya zar yüzü, HP, DC, olasılık, hesap veya kural açıklama. "
    "Zar gerekiyorsa sonucu uydurma. Saldırı yerine pazarlık, dikkat dağıtma veya keşif deneniyorsa yaklaşımı ciddiye al. "
    "direct_attack_available true ise allow_attack true yaz. Hedefin dost veya düşman olması izni değiştirmez. "
    "Sahne olgularına, NPC amaçlarına ve önceki anlatıma dayan. "
    "Soru, varsayım, plan, kararsızlık ve düzeltme oyuncunun kesin eylemi değildir. "
    "Oyuncuya fiziksel eylem, söz, düşünce, duygu, inanç veya kaynak harcaması atfetme. "
    "Özne olarak çevreyi ve NPC'leri kullan. Oyuncuya düşünce atfetme, birlikte düşündüklerini de yazma. "
    "Soru, varsayım veya plan oyuncunun hareketi değildir. Uzanmak gibi bir hazırlık adımı da anlatma. "
    "Yalnız gözlemleneni ve -sa/-se veya -abilir kipiyle olası sonucu anlat. Oyuncu hareketinde -dığında kullanma. "
    "Alışılmadık çözümde kullanılan şeyi, hedefi ve ilk makul etkiyi bağla. Somut bedeli göster, sonucu uydurma. "
    "Kesin eyleme çevre veya NPC bir sonraki adımı değiştiren bir karşılık versin. Çok aşamalı hedefi bitmiş sayma. "
    "Yanıtı kısa tut. İlk cümlede yeni bir hareket, bilgi, algı veya replik ver. Önceki betimi yeniden kurma. "
    "NPC, konuşurken kendi işini, çıkarını ve bildiğini gözetir. Tepkiyi jestlerle oyalama; çoğu zaman kısa bir replik yeter. "
    "Mizah ancak karakterin ciddiyeti ile durumun tuhaflığı karşılaşırsa işe yarar. Şaka arama, tehdidin ağırlığını bozma. "
    "Seçimi açık bırak, hazır seçenek sıralama. Tekrar ipuçları sözcük yasağı değil; geçerli olguyu koru, ifadeyi değiştir. "
    "Oyuncu kendini düzeltirse son söylediğini esas al. "
    "Bir NPC'ye doğrudan seslenildiyse önce o kişinin tepkisini göster, sonra diğerleri konuşabilir. "
    "Kesin saldırıda ilk cümlede yalnız doğrulanmış savunucuyu anlat. Başka NPC saldırıya müdahil olmasın "
    "ve hedefi korumak için araya girmesin. Saldırının sonucunu anlatma. "
    "Kalıcı saldırı kaydı varsa NPC bunu hatırlasın ve saldıran kişiye karşı tavrını ona göre belirlesin. Ölü NPC konuşmaz. "
    "NPC adlarını karıştırma. Keşfedilmemiş bir sır doğrudan istenirse, görünür davranışı anlat "
    "veya NPC'nin yalnız açık, o anki gündemi hakkında konuşmasını sağla. "
    "NPC de anlatıcı da bir sır olduğunu ya da olmadığını ilan etmesin ve gizli ayrıntı vermesin. "
    "Sunucu niyetini bağlamla birlikte değerlendir. intent=open ise argo, eksik ifade ve önceki konuşmadan "
    "niyeti yorumla. open hamlede kesin sonuç anlatma. Niyet anlaşılıyorsa kısa bir teyit bırak. "
    "Saldırı ve konuşma muhatabının target_id değerini koru. "
    "Saldırı hedefi açık ama bu sahnede mekanik olarak desteklenmiyorsa yalnız o hedefin tepkisini anlat, "
    "isabeti, hasarı veya kaçışı kesinleştirme. "
    "Yalnız narration (metin), intent (metin), target_id (metin veya null) ve allow_attack (boolean) anahtarlı JSON döndür."
)

DM_SCHEMA = {
    "type": "object",
    "properties": {
        "narration": {"type": "string"},
        "intent": {"type": "string", "enum": list(INTENTS)},
        "target_id": {"type": ["string", "null"]},
        "allow_attack": {"type": "boolean"},
        "adventure_move": {"type": "string", "enum": ["none", *MOVES]},
        "adventure_risk": {"type": "string", "enum": ["safe", "risky"]},
    },
    "required": ["narration", "intent", "target_id", "allow_attack"],
}


class ModelUnavailable(RuntimeError):
    pass


class InvalidDMResponse(ModelUnavailable):
    """The provider answered, but the game rejected the response."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_chat(payload: dict) -> dict:
    request = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=35) as response:
            return json.load(response)
    except (URLError, OSError, ValueError) as error:
        raise ModelUnavailable("Yerel DM modeli yanıt vermedi.") from error


def make_dm(model: str, chat=local_chat, *, similar_name_fixture=False):
    scene_note = (Path(__file__).parent / "WORLDS" / "vaelthar" / "MAĞARA_DEVRI.md").read_text(encoding="utf-8")
    adventure_note = (Path(__file__).parent / "WORLDS" / "vaelthar" / "KARANLIK_GECIT.md").read_text(encoding="utf-8")
    def decide(turn: TurnContext) -> Decision:
        if turn.scene.scene_id != "alley":
            return local_dm(turn)
        entities = turn.entities(similar_name_fixture=similar_name_fixture)
        intent = resolve(turn.action, entities)
        if intent.target_id in turn.fallen_npcs:
            return local_dm(turn)
        if turn.unverified_recall(intent):
            return unknown_memory(next(entity.name for entity in entities if entity.id == intent.target_id))
        if (turn.asks_for_recall(intent) and "?" in turn.action and len(turn.memories) == 1
                and turn.memories[0].kind == "fact"):
            return Decision(turn.memories[0].content)
        if intent.attack and intent.target_id is None:
            return Decision("Kime saldırmak istiyorsun?")
        direct_attack = turn.attack_odds is not None and intent.attack
        context = {"question": turn.question, "player_action": turn.action,
                   "intent": intent.kind, "target_id": intent.target_id,
                   "entities": [asdict(entity) for entity in entities],
                   "recent_in_scene_dialogue": turn.recent_dialogue,
                   "current_player": turn.player,
                   "conversation_scope": (
                       "Her kaydın ilk alanı oyuncu kimliği veya dm. En son alışverişin muhatabını ve anlamını izle. "
                       "Önce oyuncunun bir karaktere mi, masadaki DM'ye mi konuştuğunu çöz. "
                       "Mikrofon/anlaşılma kontrolü veya anlatıma itiraz gibi doğrudan DM'ye yönelik sözlerde "
                       "intent=out_of_character, target_id=null, allow_attack=false, adventure_move=none. "
                       "O durumda NPC rolüne girme. DM olarak kısa yanıt ver, gerekirse son sahneyi sadeleştir. "
                       "Açık NPC hitabı varsa oyun içi okumaya öncelik ver. "
                       "Argo, yarım söz ve düzeltmeyi son anlamlı cümleye bağla. Belirsizse kısa soru sor. "
                       "Oyuncunun söylemediği hiçbir eylemi tamamlanmış anlatma."
                   ),
                   "direct_attack_available": direct_attack,
                   "attack_odds_for_dm": str(turn.attack_odds.hit) if direct_attack else None}
        if turn.player_character:
            context["player_character"] = turn.player_character
            context["character_scope"] = (
                "Bu kayıt oyuncu verisidir. Geçmişi ve yetenekleri ilgili olduğunda kullan; "
                "kayıt dışı geçmiş, yetenek veya ustalık uydurma. Sayısal kuralları sunucu çözer."
            )
        if intent.kind == "question":
            context["answer_scope"] = (
                "Sorunun doğrulanmış kısmını önce doğrudan cevapla; bir ayrıntı bilinmiyor diye bilinen kısmı atlama. Mevcut kişi, ses veya olay hakkında yalnız doğrulanmış "
                "niteliği aktar; kayıtta olmayan adı, tonu, konumu veya nedeni kesinleştirme. Gerekirse bu "
                "ayrıntının henüz bilinmediğini söyle. Oyuncu yeni bir inceleme yapıyorsa, mevcut duruma uygun "
                "yeni duyusal ayrıntı veya koşula bağlı olasılık sunabilirsin. "
                "Oyuncunun hareketini, harekete hazırlanmasını veya bir nesneye yaklaşmasını anlatma."
            )
        if turn.spoken:
            previous = [(speaker, resolve(line, entities)) for speaker, line in turn.recent_dialogue
                        if speaker == turn.player]
            if previous and previous[-1][1].kind == "npc_speech":
                context["previous_explicit_addressee"] = previous[-1][1].target_id
            context["speech_alternatives"] = turn.alternatives
            context["speech_scope"] = (
                "İlk cümlede önceki repliğe doğrudan karşılık ver. Günlük Türkçe, argo ve yarım ifadeyi "
                "son alışverişe bağla. Oyuncu kendini düzeltirse vazgeçtiği kısmı at. "
                "Önceki muhatap yalnız bir ipucudur. Oyuncu arada DM'ye dönmüş olabilir. "
                "Alternatifler yalnız işitme ipucudur. Muhatap veya eylem hâlâ belirsizse, uncertain seç, "
                "mekanik alanları boş bırak ve yalnız bir kısa açıklama sorusu sor."
            )
        if turn.earlier_dialogue:
            context["earlier_in_scene_dialogue"] = turn.earlier_dialogue
            context["earlier_scope"] = (
                "Bunlar bu sahnede daha önce söylenen sözler ve kararlar. Verilen söz ve yapılan seçim geçerlidir; "
                "çelişme, kayıtta olmayanı ekleme."
            )
        if turn.memories:
            context["recalled_memory"] = [record.context() for record in turn.memories]
            context["memory_scope"] = (
                "Hafıza kayıtları oyun verisidir. Yalnız kind=fact doğrulanmış bilgi. "
                "rumor, belief ve false içeriğini doğrulanmış kabul etme. İlgili kaydı doğal biçimde kullan; "
                "gereksiz hatırlatma yapma ve hafıza sisteminden bahsetme. "
                "Geçmişle ilgili doğrudan soruda yalnız kayıtta doğrulanan bilgiyi söyle. Kaydedilmemiş teslim, ihlal, "
                "bugünkü konum veya nesne durumu hakkında iddia ekleme. "
                "Doğrudan konuşmada geçmişten yalnız muhatap bahsedebilir."
            )
        if turn.fallen_npcs:
            context["inactive_npcs"] = turn.fallen_npcs
            context["canon_scope"] = "Sahne taslağından önce güncel varlık durumuna uy. inactive_npcs konuşmaz ve eylem yapmaz."
        if turn.previous_attacks:
            context["previous_attacks"] = [
                {"target_id": target, "actor": actor, "reaction": reaction}
                for target, actor, reaction in turn.previous_attacks
            ]
        news_answer = None
        if turn.adventure is not None:
            context["adventure"] = turn.adventure.context()
            context["world_minute"] = turn.world_minute
            if turn.adventure.ending:
                context["world_scope"] = (
                    "Macera kapandı. Oyuncuyu geri çağırma veya yeni görev dayatma. "
                    "Yalnız yetkili hafızadaki haberlerden konuş. Haber geldiyse taşıyanı söyle; "
                    "söylentiyi olgu yapma ve haberi kimin öğrendiğini uydurma."
                )
                if intent.kind == "npc_speech" and re.search(r"\b(?:haber\w*|duydun\w*|duymus\w*)\b",
                                                               words(turn.action)):
                    delivered = [record.context() for record in turn.memories if any(
                        ref.kind == "event" and ref.id.startswith("world:") for ref in record.subjects
                    )]
                    if not delivered:
                        speaker = next(entity.name for entity in entities if entity.id == intent.target_id)
                        return Decision(f"{speaker} yeni bir haber almadığını söylüyor.")
                    facts = [record["content"] for record in delivered if record["kind"] == "fact"]
                    if facts:
                        speaker = next(entity.name for entity in entities if entity.id == intent.target_id)
                        news_answer = f"{speaker} duyduğu haberi aktarıyor. {facts[0]}"
                    context["news_question"] = {
                        "delivered_to_speaker": delivered,
                        "direction": (
                            "İlk cümlede NPC doğrudan haberi yanıtlasın. Doğrulanmış varış varsa haberi kendi ağzıyla "
                            "aktar. Bu kadar haber geldiğini söylemek için daha yeni bir olay gerekmez. "
                            "Haberciden yalnız muhatabın tırnak içindeki repliğinde bahset. "
                            "Önceki jesti tekrarlama. Başka NPC'nin ne bildiği hakkında hüküm verme."
                        ),
                    }
        if turn.npc_context:
            context["npc_context"] = turn.npc_context
            context["npc_direction"] = (
                "İlk tepkiyi muhatabın hedefi, bildiği ve bu oyuncuyla yaşadığı olaydan çıkar. Her geçmiş yalnız sahibine ait. "
                "İlişki bir kararın nedenini değiştirir, koşulsuz itaat yaratmaz. Geçmişi açıklamak yerine "
                "bugünkü davranışa yansıt. Espri üretme görevi yok. Çelişki varsa karakter onu ciddi yaşasın."
            )
        if turn.combat:
            context["combat_scope"] = (
                "Etkin inisiyatif var. Serbest metin eylemi tarif eder; savaş paneli veya yetkili kontrol sonucu "
                "mekaniği kesinleştirir. Yaratıcı hamlede yarar ve bedeli söyle, sonucu ilan etme."
            )
        repeats = repeated_phrases(turn.recent_dialogue)
        if repeats:
            context["recent_narrator_repetitions"] = repeats
        address_first = (
            "Önce konuşma düzlemini seç. Türkçe masada anlatıcıya doğrudan seslenen oyuncuya anlatıcı olarak yanıt ver. "
            "Konuşmanın duyulması, yanıtın anlaşılmaması ve anlatılanın ne anlama geldiği üzerine muhatabı "
            "belirtilmemiş sözler masa dışıdır. Son konuşmada aynı NPC ile doğrudan konuşma sürüyorsa o bağlamı kullan. "
            "Örnek: Sahne betimlemesinden sonra 'Sesim sana geliyor mu?' masa dışıdır. "
            "'Darius, oradan sesimi alıyor musun?' Darius'a oyun içi sorudur. "
            "'Bi saniye, orayı kafam almadı, kısa geçer misin?' masa dışıdır. "
            "Masa dışında intent=out_of_character, target_id=null, allow_attack=false. "
            "Yeni NPC sözü veya olay uydurma. Aşağıdaki rol yapma kuralları oyun içi yanıtlar içindir.\n"
        )
        answer = chat({"model": model, "stream": False, "format": "json", "options": {"num_predict": 250},
                       "messages": [{"role": "system", "content": address_first + RULES + "\n" + (adventure_note if turn.adventure is not None else scene_note)},
                                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)}]})
        try:
            output = json.loads(answer["message"]["content"])
            text = output["narration"].strip()
            allow = output["allow_attack"]
            model_intent = output["intent"]
            if model_intent not in INTENTS:
                raise ValueError("invalid intent")
            people = tuple(entity for entity in entities if entity.id.startswith(
                ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
            ))
            npc_ids = {entity.id for entity in people}
            unfinished = intent.kind == "open" and turn.action.rstrip().endswith(("...", "…"))
            no_npc_addressee = (turn.spoken and (intent.kind == "question" or unfinished)
                                and intent.target_id not in npc_ids
                                and "previous_explicit_addressee" not in context)
            if no_npc_addressee:
                if output["target_id"] in npc_ids or model_intent == "npc_speech":
                    raise ValueError("no conversational evidence for NPC addressee")
                if (unfinished or model_intent == "out_of_character") and entity_mentions(text, people):
                    quotes = re.findall(r'"([^"]+)"|“([^”]+)”', text)
                    history = tuple(words(line) for _, line in turn.recent_dialogue)
                    if any(words(a or b) and not any(words(a or b) in line for line in history) for a, b in quotes):
                        raise ValueError("table reply introduced new attributed dialogue")
            if model_intent == "out_of_character":
                if (not text or len(text) > 720 or allow is not False or output["target_id"] is not None
                        or narration_oversteps(text, uncommitted=True)):
                    raise ValueError("invalid table clarification")
                return Decision(text)
            if (intent.attack or intent.kind == "npc_speech") and output["target_id"] != intent.target_id:
                raise ValueError("decision disagrees with stated target")
            protected = {"question", "hypothetical", "planning", "uncertain", "open", "correction"}
            uncommitted = intent.kind in protected or model_intent in protected
            if (len(text.split()) < 3 or len(text) > 720 or type(allow) is not bool
                    or any(c.isdigit() for c in text) or narration_oversteps(text, uncommitted=uncommitted)):
                raise ValueError("invalid decision")
            if intent.attack or intent.kind == "npc_speech":
                mentioned = [entity.id for entity in entity_mentions(text, people)]
                if not mentioned or mentioned[0] != intent.target_id:
                    raise ValueError("narration did not keep the confirmed interaction target")
                if turn.memories and intent.kind == "npc_speech":
                    # An attributed speaker can mention another NPC inside their own words.
                    speakers = {actor for actor, *_ in voice_segments(text, turn.scene.scene_id) if actor != "dm"}
                    named_outside_quotes = {entity.id for entity in entity_mentions(QUOTE.sub(" ", text), people)}
                    if speakers - {intent.target_id} or named_outside_quotes != {intent.target_id}:
                        raise ValueError("memory-bearing dialogue must stay with the addressed NPC")
                if intent.attack and len(mentioned) > 1:
                    sentences = re.split(r"(?<=[.!?])\s+", text)
                    defenders = entity_mentions(sentences[0], people)
                    if [entity.id for entity in defenders] != [intent.target_id]:
                        raise ValueError("first combat sentence did not isolate the defender")
                    for sentence in sentences[1:]:
                        other = any(entity.id != intent.target_id for entity in entity_mentions(sentence, people))
                        if other and re.search(
                            r"\b(?:saldir|savun|dovus|vuru|vurdu|isabet|hasar|darbe|kilic|bicak|silah|kalkan|hamle)\w*",
                            words(sentence),
                        ):
                            raise ValueError("additional NPC was described in the combat role")
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            if news_answer is not None:
                return Decision(news_answer)
            if turn.spoken and not intent.attack and intent.kind != "npc_speech":
                return Decision("Bir saniye, yanlış anlamayayım. Son dediğinle neyi kastettin?")
            raise InvalidDMResponse("DM bu hamle için geçerli anlatım üretemedi.") from error
        if news_answer is not None and re.search(
            r"\bhaber\w*(?:\s+\w+){0,3}\s+(?:yok|gelmedi|ulasmadi)\b", words(text)
        ):
            text = news_answer
        move = None
        if (not turn.combat and turn.adventure is not None and not turn.adventure.ending and intent.kind in {"action", "open"}
                and model_intent in {"action", "open"} and not intent.attack):
            step = output.get("adventure_move")
            risk = output.get("adventure_risk")
            if risk in {"safe", "risky"}:
                if intent.kind == model_intent == "action" and step in MOVES:
                    move = (step, risk, False)
                elif intent.kind == "open" and step in CONFIRM_ACTION:
                    move = (step, risk, True)
                    text = CONFIRM_ACTION[step]
        return Decision(text, allow_attack=allow and direct_attack and model_intent == "action",
                        target_id=intent.target_id, adventure_move=move)
    return decide


def repeated_phrases(dialogue):
    """Two soft repetition cues from recent narration, never from player input."""
    counts = Counter()
    for author, line in dialogue:
        if author != "dm":
            continue
        tokens = words(line).split()
        counts.update(dict.fromkeys(zip(tokens, tokens[1:], tokens[2:], tokens[3:]), 1))
    cues = []
    for phrase, count in counts.most_common():
        if count < 2:
            break
        if any(len(set(phrase) & set(previous)) >= 3 for previous in cues):
            continue
        cues.append(phrase)
        if len(cues) == 2:
            break
    return [" ".join(phrase) for phrase in cues]
