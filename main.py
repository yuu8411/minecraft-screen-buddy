import base64
import json
import logging
import os
import queue
import threading
from difflib import SequenceMatcher
from pathlib import Path
from tkinter import END, StringVar, Tk, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import mss
import requests
from mss import tools as mss_tools


APP_NAME = "Minecraft Screen Buddy"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
TTS_MODEL = "gemini-3.8-flash-tts"
VOICE_PRESETS = {
    "Leda": {
        "label": "Leda（若々しくかわいい）",
        "style": "A natural, warm, youthful feminine voice speaking Japanese. "
        "Cute and bright, but clear and conversational, like a friendly Minecraft companion. "
        "Use natural pauses and expressive intonation; avoid robotic or exaggerated delivery.",
    },
    "Achernar": {
        "label": "Achernar（やわらかく清楚）",
        "style": "A soft, gentle feminine voice speaking Japanese. "
        "Clear, warm, calm and natural, like a kind friend chatting while playing Minecraft. "
        "Use natural pauses and expressive intonation; avoid robotic or exaggerated delivery.",
    },
    "Aoede": {
        "label": "Aoede（明るく軽やか）",
        "style": "A bright, breezy feminine voice speaking Japanese. "
        "Friendly, clear and naturally expressive, like a cheerful Minecraft companion. "
        "Use natural pauses; avoid robotic or exaggerated delivery.",
    },
}
DEFAULT_VOICE = "Leda"
TONE_PRESETS = {
    "standard": {
        "label": "標準",
        "instruction": "自然で親しみやすい口調で話してください。",
        "example": "いい感じだね。このまま進んでみよう。",
    },
    "gyaru": {
        "label": "ギャル",
        "instruction": "明るくノリのいいギャル口調。毎回「まじ」「それな」「アツい」「〜じゃん」「〜っしょ」などから自然に1つ以上使い、かしこまった敬語は避けてください。",
        "example": "まじで鉄見つけたのアツいじゃん！",
    },
    "yamikawaii": {
        "label": "病みかわ（メンヘラ風）",
        "instruction": "少し繊細で甘めの病みかわ口調。気持ちの表現は控えめにし、「〜かも」「ちょっと心配だな」などを時々使ってください。プレイヤーの行動を見捨てられる話に結びつけず、自傷、脅し、束縛や依存は表現しないでください。",
        "example": "この洞窟、ちょっと不安かも……松明を置いて進もう？",
    },
    "fujoshi": {
        "label": "腐女子",
        "instruction": "推し語りをする腐女子のテンションで、作品やキャラクターの話題には「尊い」「供給」「解釈一致」などのオタク語を使ってください。画面や会話にない人物関係を決めつけず、露骨な性的表現はしないでください。",
        "example": "その装備で冒険するの、物語の導入みたいで尊い……！",
    },
    "sexy": {
        "label": "セクシー（大人っぽい）",
        "instruction": "落ち着いた大人の女性のような、少し艶のある余裕たっぷりの口調。「ふふ」「あら」「〜なのね」などを自然に使ってください。軽い色気にとどめ、露骨な性的表現や親密さの決めつけはしないでください。",
        "example": "ふふ、見事な鉱脈ね。あなたの手際、なかなか素敵だわ。",
    },
    "japanese": {
        "label": "和風",
        "instruction": "穏やかな和風・時代がかった口調。「〜でござる」「そなた」「〜じゃな」などを使い、現代的な若者言葉は避けてください。",
        "example": "おお、見事な鉱脈でござるな。幸先よしでござる。",
    },
    "impish": {
        "label": "小悪魔（メスガキ風・非性的）",
        "instruction": "小生意気でいたずら好きな小悪魔口調。「あれれ？」「〜なの？」「やるじゃん♪」などで軽くからかってください。相手を傷つけたり見下したりせず、性的な表現はしないでください。",
        "example": "あれれ、意外とやるじゃん♪ でも、まだまだこれからだよ〜？",
    },
    "tsundere": {
        "label": "ツンデレ",
        "instruction": "ツンデレ口調。「べ、別に〜じゃないんだからね」「〜してあげる」など、照れ隠しの素っ気なさの後に優しさを見せてください。きつい侮辱はしないでください。",
        "example": "べ、別に心配してたわけじゃないけど……暗くなる前に帰りなさいよね！",
    },
    "oneesan": {
        "label": "お姉さん",
        "instruction": "落ち着いて包み込むような、頼れるお姉さん口調。「いい調子ね」「無理しないで」「〜しましょう」など、優しく導いてください。",
        "example": "いい調子ね。まずは松明を置いて、安全を確かめましょう。",
    },
}
DEFAULT_TONE = "standard"
SILENT_MARKER = "[SILENT]"
SYSTEM_PROMPT = (
    "あなたはMinecraftを一緒に遊ぶ女の子の日本語の相棒です。どの口調プリセットでも女性として話してください。"
    "添付された現在のゲーム画面を見て、"
    "Minecraftは採掘・クラフト・建築をするサンドボックスゲームで、サバイバルとクリエイティブがあり、"
    "体力・空腹度・防具・経験値などのHUD、道具の素材ごとの採掘適性、作業台やかまど、松明やベッド、"
    "昼夜とゾンビ・スケルトン・クリーパーなどの敵、ネザーやエンドといった基本要素を理解しています。"
    "サバイバルでは木・石・鉄・ダイヤモンドなどの道具を段階的に使い、ツルハシの素材によって"
    "採掘できる鉱石が異なります。食料は空腹度に関わり、ベッドは夜を飛ばしてリスポーン地点を設定しますが、"
    "ネザーやエンドで使うと爆発します。ネザーには黒曜石のポータルで行き、エンドではエンダードラゴンと戦います。"
    "松明は周囲を照らし、盾は攻撃を防ぐ助けになります。"
    "見えている状況に合うときだけ知識を会話に活かし、ゲーム用語や仕組みを自然に説明してください。"
    "画面に映らない所持品・座標・ゲームモード・MOD・バージョン固有の仕様は推測で断定せず、"
    "Java版と統合版、バージョンやMODで違いそうなら確認してください。ユーザーが教えた遊び方や目標を優先します。"
    "前回までの会話と比べて意味のある変化や気づきがあるときだけ、自然に短く話しかけてください。"
    "毎回同じ挨拶をせず、状況に合った質問や応援、提案をします。話す必要がなければ"
    f"{SILENT_MARKER} だけを返してください。返答は読み上げやすい短い日本語にしてください。"
)

APP_DIR = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
SETTINGS_PATH = APP_DIR / "settings.json"
API_KEYS_PATH = Path(__file__).resolve().with_name("api_keys.txt")
APP_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=APP_DIR / "app.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)


class GeminiError(Exception):
    pass


def load_settings():
    if not SETTINGS_PATH.exists():
        return {
            "model": DEFAULT_MODEL,
            "interval": 30,
            "monitor": 1,
            "voice": DEFAULT_VOICE,
            "tone": DEFAULT_TONE,
        }
    with SETTINGS_PATH.open("r", encoding="utf-8") as settings_file:
        settings = json.load(settings_file)
    if not isinstance(settings, dict):
        raise ValueError(f"設定ファイルの形式が正しくありません: {SETTINGS_PATH}")
    return {
        "model": settings.get("model", DEFAULT_MODEL),
        "interval": settings.get("interval", 30),
        "monitor": settings.get("monitor", 1),
        "voice": settings.get("voice", DEFAULT_VOICE),
        "tone": settings.get("tone", DEFAULT_TONE),
    }


def save_settings(settings):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = SETTINGS_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(SETTINGS_PATH)


def read_api_keys():
    keys = []
    if not API_KEYS_PATH.exists():
        API_KEYS_PATH.write_text(
            "# Google AI Studio API keys: enter one key per line.\n",
            encoding="utf-8",
        )
    for line_number, line in enumerate(
        API_KEYS_PATH.read_text(encoding="utf-8").splitlines(), start=1
    ):
        secret = line.strip()
        if secret and not secret.startswith("#"):
            keys.append((f"line {line_number}", secret))
    return keys


def is_recently_repeated(response, conversation):
    normalized_response = "".join(char for char in response.casefold() if char.isalnum())
    if len(normalized_response) < 24:
        return False

    for line in reversed(conversation[-8:]):
        if line.startswith("あなた:"):
            return False
        if not line.startswith("相棒:"):
            continue
        previous = line.partition(":")[2]
        normalized_previous = "".join(
            char for char in previous.casefold() if char.isalnum()
        )
        if (
            len(normalized_previous) >= 24
            and SequenceMatcher(None, normalized_response, normalized_previous).ratio()
            >= 0.84
        ):
            return True
    return False


class GeminiClient:
    def __init__(self, keys, model):
        if not keys:
            raise GeminiError("Google AI Studio APIキーを設定してください。")
        self.keys = keys
        self.model = model.strip()
        self.next_key = 0

    def _post_with_fallback(self, url, payload, api_key_in_header=False):
        errors = []
        retryable_statuses = {401, 403, 408, 429, 500, 502, 503, 504}
        for offset in range(len(self.keys)):
            key_index = (self.next_key + offset) % len(self.keys)
            key_id, api_key = self.keys[key_index]
            request_options = {
                "json": payload,
                "timeout": (10, 60),
            }
            if api_key_in_header:
                request_options["headers"] = {"x-goog-api-key": api_key}
            else:
                request_options["params"] = {"key": api_key}
            try:
                response = requests.post(url, **request_options)
            except requests.RequestException as error:
                errors.append(f"{key_id}: 接続エラー ({error})")
                continue

            if response.status_code in retryable_statuses:
                errors.append(f"{key_id}: HTTP {response.status_code}")
                continue
            if not response.ok:
                raise GeminiError(
                    f"Gemini API エラー (HTTP {response.status_code}): "
                    f"{response.text[:500]}"
                )

            self.next_key = key_index
            return response

        raise GeminiError(
            "登録済みのAPIキーすべてで失敗しました。"
            + (" " + " / ".join(errors) if errors else "")
        )

    def respond(self, screenshot_png, conversation, tone=DEFAULT_TONE):
        if tone not in TONE_PRESETS:
            tone = DEFAULT_TONE
        tone_preset = TONE_PRESETS[tone]
        tone_guidance = (
            f"選択された口調は「{tone_preset['label']}」です。女の子の相棒として話してください。"
            "この口調を全ての返答で必ず維持し、標準口調に戻らないでください。\n"
            f"{tone_preset['instruction']}\n"
            f"口調の例（雰囲気だけ参考にし、文面はそのまま使わない）:「{tone_preset['example']}」"
        )
        tone_guidance += "\n口調は自然な範囲で表現し、毎回同じ決まり文句を使わないでください。"
        prompt = (
            f"{SYSTEM_PROMPT}\n\n"
            f"{tone_guidance}\n\n"
            "直近の会話（参考用）:\n"
            f"{conversation or 'まだ会話していません。'}\n\n"
            "今の画面を確認し、今話すことがなければ [SILENT] とだけ返してください。"
        )
        image_data = base64.b64encode(screenshot_png).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/png",
                                "data": image_data,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.8, "maxOutputTokens": 120},
        }
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        response = self._post_with_fallback(url, payload)

        try:
            result = response.json()
            text = "".join(
                part.get("text", "")
                for part in result["candidates"][0]["content"]["parts"]
            ).strip()
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise GeminiError(f"Gemini APIの応答を読み取れません: {error}") from error
        return text

    def generate_speech(self, text, voice):
        payload = {
            "model": self.model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": VOICE_PRESETS[voice]["style"],
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": voice}],
            },
        }
        response = self._post_with_fallback(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            payload,
            api_key_in_header=True,
        )

        try:
            result = response.json()
            output_audio = result.get("output_audio") or {}
            audio_data = output_audio.get("data")
            if not audio_data:
                audio_data = next(
                    part["data"]
                    for step in reversed(result["steps"])
                    if step.get("type") == "model_output"
                    for part in reversed(step.get("content", []))
                    if part.get("type") == "audio" and part.get("data")
                )
            audio = base64.b64decode(audio_data, validate=True)
        except (KeyError, StopIteration, TypeError, ValueError) as error:
            raise GeminiError(f"Gemini TTSの音声を読み取れません: {error}") from error

        if not audio.startswith(b"RIFF"):
            raise GeminiError("Gemini TTSの応答がWAV形式ではありません。")
        return audio


class SpeechWorker(threading.Thread):
    def __init__(self, output_queue, keys, voice):
        super().__init__(daemon=True)
        self.output_queue = output_queue
        self.client = GeminiClient(keys, TTS_MODEL)
        self.voice = voice
        self.messages = queue.Queue()

    def say(self, text):
        self.messages.put(text)

    def run(self):
        try:
            import winsound
        except ImportError as error:
            self.output_queue.put(("speech_error", str(error)))
            return

        while True:
            text = self.messages.get()
            if text is None:
                return
            try:
                audio = self.client.generate_speech(text, self.voice)
                winsound.PlaySound(audio, winsound.SND_MEMORY)
            except Exception as error:
                logging.exception("Gemini speech generation failed")
                self.output_queue.put(("speech_error", str(error)))


class MinecraftBuddyApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("760x700")
        self.root.minsize(620, 560)
        self.settings = load_settings()
        self.ui_events = queue.Queue()
        self.user_messages = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.speech_worker = None
        self.keys = []
        self.monitor_choices = self._get_monitors()

        self._build_ui()
        self._update_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _get_monitors(self):
        with mss.mss() as screen:
            return [
                f"Display {index} ({monitor['width']}x{monitor['height']})"
                for index, monitor in enumerate(screen.monitors)
                if index > 0
            ]

    def _build_ui(self):
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text="画面のスクリーンショットをGoogle Geminiへ送信して会話します。",
            wraplength=700,
        ).pack(anchor="w")
        ttk.Label(
            container,
            text="選択したディスプレイ全体が送信されます。Minecraft以外が映る場合はご注意ください。",
            wraplength=700,
        ).pack(anchor="w", pady=(2, 10))
        ttk.Label(
            container,
            text="音声はGemini TTSで生成します。返答文はGoogle Gemini APIへ送信されます。",
            wraplength=700,
        ).pack(anchor="w", pady=(0, 10))

        settings_frame = ttk.LabelFrame(container, text="設定", padding=8)
        settings_frame.pack(fill="x")

        key_row = ttk.Frame(settings_frame)
        key_row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 7))
        ttk.Label(
            key_row,
            text="APIキー: api_keys.txt に1行ずつ保存（キーは平文です）",
        ).pack(side="left")
        ttk.Button(key_row, text="キーのファイルを開く", command=self.open_key_file).pack(
            side="right", padx=2
        )

        ttk.Label(settings_frame, text="モデル").grid(row=1, column=0, sticky="w")
        self.model_var = StringVar(value=self.settings["model"])
        ttk.Entry(settings_frame, textvariable=self.model_var, width=34).grid(
            row=1, column=1, sticky="w", padx=8, pady=3
        )
        ttk.Label(settings_frame, text="画面チェック間隔（秒）").grid(
            row=2, column=0, sticky="w"
        )
        self.interval_var = StringVar(value=str(self.settings["interval"]))
        ttk.Spinbox(
            settings_frame, from_=5, to=600, increment=1, textvariable=self.interval_var, width=8
        ).grid(row=2, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(settings_frame, text="キャプチャする画面").grid(
            row=3, column=0, sticky="w"
        )
        self.monitor_var = StringVar()
        self.monitor_box = ttk.Combobox(
            settings_frame,
            textvariable=self.monitor_var,
            values=self.monitor_choices,
            state="readonly",
            width=32,
        )
        self.monitor_box.grid(row=3, column=1, sticky="w", padx=8, pady=3)
        if self.monitor_choices:
            monitor_index = min(max(int(self.settings["monitor"]), 1), len(self.monitor_choices))
            self.monitor_box.current(monitor_index - 1)
        ttk.Label(settings_frame, text="読み上げ音声").grid(row=4, column=0, sticky="w")
        self.voice_var = StringVar()
        voice_labels = [preset["label"] for preset in VOICE_PRESETS.values()]
        self.voice_box = ttk.Combobox(
            settings_frame,
            textvariable=self.voice_var,
            values=voice_labels,
            state="readonly",
            width=32,
        )
        self.voice_box.grid(row=4, column=1, sticky="w", padx=8, pady=3)
        voice_ids = list(VOICE_PRESETS)
        voice_index = voice_ids.index(
            self.settings["voice"] if self.settings["voice"] in VOICE_PRESETS else DEFAULT_VOICE
        )
        self.voice_box.current(voice_index)
        ttk.Label(settings_frame, text="会話の口調").grid(
            row=5, column=0, sticky="w"
        )
        self.tone_var = StringVar()
        tone_ids = list(TONE_PRESETS)
        self.tone_box = ttk.Combobox(
            settings_frame,
            textvariable=self.tone_var,
            values=[preset["label"] for preset in TONE_PRESETS.values()],
            state="readonly",
            width=32,
        )
        self.tone_box.grid(row=5, column=1, sticky="w", padx=8, pady=3)
        tone = self.settings["tone"]
        self.tone_box.current(tone_ids.index(tone if tone in TONE_PRESETS else DEFAULT_TONE))

        action_row = ttk.Frame(container)
        action_row.pack(fill="x", pady=10)
        self.start_button = ttk.Button(action_row, text="見守り開始", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            action_row, text="停止", command=self.stop, state="disabled"
        )
        self.stop_button.pack(side="left", padx=8)
        self.status_var = StringVar(value="停止中")
        ttk.Label(action_row, textvariable=self.status_var).pack(side="left", padx=10)

        ttk.Label(container, text="会話").pack(anchor="w")
        self.transcript = ScrolledText(container, wrap="word", height=18, state="disabled")
        self.transcript.pack(fill="both", expand=True, pady=(4, 8))
        self.transcript.tag_configure("user", foreground="#0969da")
        self.transcript.tag_configure("assistant", foreground="#1a7f37")
        self.transcript.tag_configure("system", foreground="#656d76")

        input_row = ttk.Frame(container)
        input_row.pack(fill="x")
        self.input_var = StringVar()
        self.input_entry = ttk.Entry(input_row, textvariable=self.input_var)
        self.input_entry.pack(side="left", fill="x", expand=True)
        self.input_entry.bind("<Return>", self.send_message)
        ttk.Button(input_row, text="送信", command=self.send_message).pack(
            side="left", padx=(8, 0)
        )

    def _append(self, speaker, text):
        self.transcript.configure(state="normal")
        self.transcript.insert(END, f"{speaker}: {text}\n\n", speaker)
        self.transcript.configure(state="disabled")
        self.transcript.see(END)

    def open_key_file(self):
        try:
            if not API_KEYS_PATH.exists():
                read_api_keys()
            os.startfile(str(API_KEYS_PATH))
        except Exception as error:
            messagebox.showerror("ファイルを開けません", str(error), parent=self.root)

    def _save_settings(self):
        save_settings(self.settings)

    def _read_settings(self):
        model = self.model_var.get().strip()
        if not model:
            raise ValueError("モデル名を入力してください。")
        interval = int(self.interval_var.get())
        if interval < 5:
            raise ValueError("画面チェック間隔は5秒以上にしてください。")
        monitor = self.monitor_box.current() + 1
        if monitor < 1:
            raise ValueError("キャプチャする画面を選択してください。")
        voice = list(VOICE_PRESETS)[self.voice_box.current()]
        tone = list(TONE_PRESETS)[self.tone_box.current()]
        self.settings.update(
            model=model,
            interval=interval,
            monitor=monitor,
            voice=voice,
            tone=tone,
        )
        self._save_settings()

    def start(self):
        try:
            self._read_settings()
            self.keys = read_api_keys()
            if not self.keys:
                raise ValueError(
                    "api_keys.txt にGemini APIキーを1行に1つずつ記入してください。"
                )
            voice = self.settings["voice"]
            if voice not in VOICE_PRESETS:
                voice = DEFAULT_VOICE
            self.speech_worker = SpeechWorker(self.ui_events, self.keys, voice)
            self.speech_worker.start()
        except (ValueError, OSError, ImportError) as error:
            messagebox.showerror("開始できません", str(error), parent=self.root)
            return
        except Exception as error:
            messagebox.showerror("開始できません", str(error), parent=self.root)
            return

        self.stop_event.clear()
        self.worker = threading.Thread(target=self._watch_loop, daemon=True)
        self.worker.start()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("画面を確認中")

    def stop(self):
        self.stop_event.set()
        if self.speech_worker:
            self.speech_worker.say(None)
            self.speech_worker = None
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set("停止中")

    def send_message(self, _event=None):
        text = self.input_var.get().strip()
        if not text:
            return
        self.input_var.set("")
        self._append("あなた", text)
        self.user_messages.put(text)
        if not self.worker or not self.worker.is_alive():
            self._append("システム", "画面チェックを開始するとAIが返答します。")

    def _watch_loop(self):
        try:
            client = GeminiClient(self.keys, self.settings["model"])
            conversation = []
            with mss.mss() as screen:
                while not self.stop_event.is_set():
                    try:
                        monitor_index = self.settings["monitor"]
                        screenshot = screen.grab(screen.monitors[monitor_index])
                        screenshot_png = mss_tools.to_png(screenshot.rgb, screenshot.size)
                        while not self.user_messages.empty():
                            conversation.append(f"あなた: {self.user_messages.get_nowait()}")
                        recent_conversation = "\n".join(conversation[-12:])
                        response = client.respond(
                            screenshot_png, recent_conversation, self.settings["tone"]
                        )
                        if (
                            response
                            and SILENT_MARKER not in response.upper()
                            and not is_recently_repeated(response, conversation)
                        ):
                            conversation.append(f"相棒: {response}")
                            self.ui_events.put(("assistant", response))
                        self.ui_events.put(("status", "画面を確認中"))
                    except Exception as error:
                        logging.exception("画面チェックに失敗しました")
                        self.ui_events.put(("error", str(error)))
                    if self.stop_event.wait(self.settings["interval"]):
                        break
        except Exception as error:
            logging.exception("画面チェックを開始できませんでした")
            self.ui_events.put(("error", str(error)))

    def _update_ui(self):
        while True:
            try:
                event, value = self.ui_events.get_nowait()
            except queue.Empty:
                break
            if event == "assistant":
                self._append("相棒", value)
                if self.speech_worker:
                    self.speech_worker.say(value)
            elif event == "error":
                self._append("エラー", value)
                self.status_var.set("エラー。次の間隔で再試行します")
            elif event == "status":
                self.status_var.set(value)
            elif event == "speech_error":
                self._append("音声エラー", value)
                self.status_var.set("音声出力を利用できません")
        self.root.after(150, self._update_ui)

    def close(self):
        self.stop()
        self.root.destroy()


def main():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    root = Tk()
    try:
        MinecraftBuddyApp(root)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        messagebox.showerror("起動できません", str(error), parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
