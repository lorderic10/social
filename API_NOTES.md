# KI-Anbindungen

Die Anbindungen wurden anhand der Anbieter-Dokumentation vom 20. Oktober 2026 umgesetzt. Die Modell-IDs für OpenAI-Bilder wurden am 11. Dezember 2026 erneut geprüft. Modell-IDs lassen sich mit `python -m social settings model` ändern. Die Tests simulieren Anbieterantworten mit `httpx.MockTransport`.

OpenAI hat `gpt-image-1.5` am **1. Dezember 2026** abgeschaltet. Bei bestehenden Tresoren mit diesem gespeicherten Modell setzt `python -m social settings model image openai` das Bildmodell auf die neue Vorgabe `gpt-image-2.6-flare`. Für das Chatmodell `gpt-4.1-mini` ist die Abschaltung am **14. Januar 2027** angekündigt. [OpenAI-Abschaltungen](https://developers.openai.com/api/docs/deprecations)

## Chat und Agentenwerkzeuge

- **OpenAI:** `POST https://api.openai.com/v1/responses`. Der Client verwendet `store: false` und führt die vollständigen Ausgabeobjekte einschließlich verschlüsselter Reasoning-Elemente in die nächste Anfrage über. Funktionsaufrufe erhalten passende `function_call_output`-Elemente mit `call_id`. Voreinstellung: `gpt-4.1-mini`. Quellen: [Function calling](https://developers.openai.com/api/docs/guides/function-calling), [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini).
- **Anthropic:** `POST https://api.anthropic.com/v1/messages`, `x-api-key` und `anthropic-version: 2023-06-01`. Der vollständige Assistant-Inhalt bleibt erhalten; alle parallelen `tool_use`-Aufrufe erhalten gemeinsam eine unmittelbar folgende User-Nachricht mit `tool_result`-Blöcken. Voreinstellung: das weiterhin aktive `claude-sonnet-4-6`. Quellen: [Messages API](https://platform.claude.com/docs/en/api/messages/create), [Tool-Ergebnisse](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls), [Sonnet 4.6](https://platform.claude.com/docs/en/models/sonnet-4-6/overview).
- **DeepSeek:** `POST https://api.deepseek.com/chat/completions`. Voreinstellung: `deepseek-flash`. Beim Werkzeugzyklus bleibt die vollständige Assistant-Nachricht einschließlich `reasoning_content` erhalten. Dieses Feld ist im Thinking-Modus bei Werkzeugen für Folgerequests erforderlich. Quellen: [Modelle](https://api-docs.deepseek.com/quick_start/pricing/), [Thinking und Tool Calls](https://api-docs.deepseek.com/guides/thinking_mode/).
- **MiniMax:** `POST https://api.minimax.io/v1/chat/completions`. Voreinstellung: `MiniMax-M3.1-Flash`. Der Client behält die vollständige Assistant-Nachricht, `tool_calls`, `reasoning_content` und etwaige `<think>`-Abschnitte im API-Protokoll. Die sichtbare Antwort enthält keine `<think>`-Abschnitte. Quelle: [OpenAI-kompatible MiniMax-API](https://platform.minimax.io/docs/api-reference/text-openai-api).

Es werden höchstens acht Werkzeugrunden und 32 Aufrufe pro Chat ausgeführt. Anfragen sind auf 2 MiB JSON, Werkzeugargumente auf 32 KiB und einzelne Werkzeugergebnisse auf 128 KiB begrenzt. Zu große Argumente werden nicht ausgeführt; zu große Ergebnisse werden durch eine ausdrückliche Fehlermeldung ersetzt. Ausschließlich explizit deklarierte Anwendungsfunktionen gelangen zum übergebenen Executor. Unbekannte Namen und ungültige JSON-Argumente werden als Werkzeugfehler zurückgemeldet. Der Client bietet selbst keine Shell-, Browser- oder Dateizugriffswerkzeuge an. Die Anwendung muss Werkzeugparameter prüfen und ihre Kontodaten ohne Passwörter an das Modell übergeben.

## Bilder und Videos

- **OpenAI-Bilder** verwenden `POST /v1/images/generations`, standardmäßig mit `gpt-image-2.6-flare`. Der Adapter speichert die Bilddaten lokal. [Images API](https://developers.openai.com/api/reference/resources/images/methods/generate), [GPT-Image-2.6 Flare](https://developers.openai.com/api/docs/models/gpt-image-2.6-flare)
- **MiniMax-Bilder:** `POST /v1/image_generation` mit `image-01`, anschließend Download der zurückgegebenen Bildadresse. Quelle: [Text to Image](https://platform.minimax.io/docs/api-reference/image-generation-t2i).
- **MiniMax Hailuo 2.3** bleibt das Standardmodell für Videos. Die Anwendung startet den Auftrag mit [`POST /v1/video_generation`](https://platform.minimax.io/docs/api-reference/video-generation-t2v), fragt [`GET /v1/query/video_generation?task_id=…`](https://platform.minimax.io/docs/api-reference/video-generation-query) ab und bezieht nach `Success` über [`GET /v1/files/retrieve?file_id=…`](https://platform.minimax.io/docs/api-reference/file-management-retrieve) die Downloadadresse. `Fail` wird als abschließender Fehler behandelt.
- **MiniMax H3-NC** nutzt [`POST /v2/video_generation`](https://platform.minimax.io/docs/api-reference/video-generation-v2-create) mit `MiniMax-H3-NC`, 6 Sekunden, 768P, 9:16 und Ton. Der Python-Adapter unterstützt zusätzlich zum Text über `start_video(prompt, model, reference_images=(pfad,))` bis zu drei lokale JPEG-Dateien als Referenzen. Bei jedem Aufruf werden diese als Base64-Daten an MiniMax übertragen. In der CLI lässt sich dafür `--reference-image DATEI` bis zu dreimal angeben. Es gelten 7000 Zeichen inklusive Kanalkontext, 30 MB pro Bild und 64 MB für die gesamte V2-Anfrage. Der [Statusabruf](https://platform.minimax.io/docs/api-reference/video-generation-v2-query) erfolgt per `GET /v2/query/video_generation/{task_id}` anhand der beim Start gespeicherten Modell-ID. Bei `succeeded` lädt der Client die Datei direkt von der zeitlich begrenzten Adresse in `task.content.url` herunter. `failed` und `cancelled` beenden den Auftrag. MiniMax erlaubt Statusabfragen für die letzten sieben Tage.
- **OpenAI-Videos:** Die öffentliche Sora- und Videos-API wurde am **24. September 2026 abgeschaltet**. Deshalb bietet das Programm kein OpenAI-Videomodell als Voreinstellung an. Die historischen `/v1/videos`, `/v1/videos/{id}` und `/v1/videos/{id}/content`-Adapter bleiben für explizit konfigurierte Modell-IDs vorhanden; daraus folgt keine aktuelle Verfügbarkeit. Für die reguläre Videoerzeugung MiniMax oder Vidu wählen. Quellen: [Abschaltungen](https://developers.openai.com/api/docs/deprecations), [Historische Videos-API](https://developers.openai.com/api/reference/resources/videos/methods/create).

Anthropic und DeepSeek werden ausschließlich für Chat verwendet. Eine Bild- oder Videoerzeugung wird bei diesen Anbietern nicht behauptet.

### Vidu Q3 Turbo

Der Videoanbieter `vidu` nutzt `viduq3-turbo` auf `https://api.vidu.com/ent/v2` mit dem Header `Authorization: Token <API-Key>`. Die [CLI-Beispiele](USAGE.md#vidu-q3-turbo) zeigen Einrichtung, Probelauf und Abruf. Der Python-Aufruf lautet `client.start_video(prompt, "viduq3-turbo", reference_images=(pfad,), duration=6, resolution="540p", audio=True, off_peak=True)`. Die Vorgabe ist 9:16. Für Querformat übergib `aspect_ratio="16:9"`. Der Prompt darf einschließlich Kanalkontext bis zu 5000 Zeichen enthalten.

- Ohne Bild verwendet der Client [`POST /text2video`](https://platform.vidu.com/docs/api-reference/video-models/vidu-q3/text-to-video) mit 1 bis 16 Sekunden Laufzeit.
- Mit 1 bis 7 lokalen Bildern verwendet er [`POST /reference2video`](https://platform.vidu.com/docs/api-reference/video-models/vidu-q3/reference-to-video) mit 3 bis 16 Sekunden Laufzeit. `images` enthält Base64-Daten-URLs in der angegebenen Reihenfolge. Die gesamte JSON-Anfrage ist auf 20 MB begrenzt. JPEG, PNG und WebP benötigen mindestens 128 Pixel pro Seite. Die längere Seite muss kürzer als das Vierfache der kürzeren sein.
- [`GET /tasks/{task_id}/creations`](https://platform.vidu.com/docs/api-reference/task-management/task-detail) liefert den Auftragsstatus. Bei `success` lädt der Client die MP4 von `creations[0].url` herunter. Bei Downloadfehlern bleibt der Auftrag abrufbar. Die CLI speichert die Auftrags-ID, die Optionen, die Zahl der Referenzen und, falls geliefert, die Credits. Sie verwirft die Bilddaten und die temporäre Downloadadresse nach der Verarbeitung.
- [`GET /credits`](https://platform.vidu.com/docs/api-reference/task-management/account-balance) liefert Guthaben, parallele Aufträge und Warteschlange pro Ressourcentyp.

Die lokale Schätzung in `social/app/ai/vidu.py` verwendet die [Vidu-Tarife](https://platform.vidu.com/docs/pricing) vom 17.12.2026. Die Werte sind Credits pro Sekunde, jeweils **Normaltarif / Off-Peak**. Off-Peak setzt `audio=true` voraus.

| Eingabe | 540p | 720p | 1080p |
| --- | ---: | ---: | ---: |
| Text | 7 / 4 | 12 / 6 | 13 / 7 |
| Text mit Referenzbildern | 4 / 2 | 10 / 5 | 13 / 7 |

### ElevenLabs

Der [Adapter](app/ai/elevenlabs.py) verwendet `https://api.elevenlabs.io` mit dem Header `xi-api-key`. [Bedienung](USAGE.md#elevenlabs) · [Authentifizierung](https://elevenlabs.io/docs/api-reference/authentication)

| CLI | API und Verhalten |
| --- | --- |
| `audio voices` | [GET /v2/voices](https://elevenlabs.io/docs/api-reference/voices/search) liefert Namen, Stimmen-IDs und Merkmale. Die Suche unterstützt Seiten über `next_page_token`. |
| `settings balance elevenlabs` | [GET /v1/user/subscription](https://elevenlabs.io/docs/api-reference/user/subscription/get) liefert Verbrauch und Limit. Die Differenz ist keine Kostenschätzung für eine Videoproduktion. |
| `audio speech` | [POST /v1/text-to-speech/{voice_id}/with-timestamps](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps) liefert Sprache und Zeitmarken. Die JSON-Datei enthält Zeichen und ihre Start- und Endzeiten in Sekunden. Bei Multilingual v2 entfällt `language_code`. |
| `audio dialogue` | [POST /v1/text-to-dialogue/with-timestamps](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps) erhält eine Liste aus Texten und Stimmen-IDs. [Eleven v4 oder v3](https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue) erzeugt die gemeinsame Tonspur. `voice_segments` ordnet die Stimmen den Dialogzeilen zu. |
| `audio sfx` | [POST /v1/sound-generation](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert) mit [SFX v3](https://elevenlabs.io/docs/overview/capabilities/sound-effects), optional 0,5 bis 30 Sekunden und Schleifenmodus. |
| `audio music` | [POST /v1/music](https://elevenlabs.io/docs/api-reference/music/compose) mit `music_v2_5` und `force_instrumental`. 3 bis 600 Sekunden, standardmäßig 30. |
| `audio lipsync` | [POST /v1/lipsync](https://elevenlabs.io/docs/api-reference/lipsync/create) mit `eleven_lipsync_v1`, Video und optionaler Ersatztonspur als Multipart-Dateien. Die lokale Inhalts-ID verweist auf die im Tresor hinterlegte `lipsync_id`. |
| `content poll` | [GET /v1/lipsync/{lipsync_id}](https://elevenlabs.io/docs/api-reference/lipsync/get) prüft denselben Auftrag. Bei `completed` wird das Ergebnis über die temporäre URL in `outputs.synced_video` abgerufen. |

Die Audioverfahren speichern MP3 mit 44,1 kHz und 128 kbit/s. Die lokale [Lip-Sync-Prüfung](app/ai/sync_input.py) akzeptiert MP4 oder MOV und optional MP3, WAV oder M4A. Je Datei sind maximal 3 GiB möglich, der Abruf ist ebenfalls auf 3 GiB begrenzt. Die Videolänge ist auf 60 Minuten begrenzt, oberhalb von 1080p auf 15 Minuten. Der Ton samt Versatz muss ins Video passen. Die Prüfung kontrolliert die technischen Eingaben. Erst das gerenderte Video zeigt, wie gut der Mund der Figur erkannt wurde.

Vidu bietet [separate Sprachsynthese mit Stimmwahl, Tempo und Emotionen](https://platform.vidu.com/docs/api-reference/audio-generation/text-to-speech). Für die native Videoausgabe nennt die [Q3-Produktseite](https://www.vidu.com/vidu-q3) Englisch, Japanisch und Chinesisch. In der bisherigen Produktion wurden die meisten Dialoge [lokal mit Piper erzeugt](profiles/frucht.gefluester/reels/ring-am-strand/dialog.py) und [nachträglich in Tonhöhe und Tempo verändert](profiles/frucht.gefluester/reels/ring-am-strand/mix.py). Für deutsche Rollendialoge empfiehlt sich die getrennte Sprachproduktion vor dem Lip-Sync.

### Schlüssel und Downloads

API-Keys werden in Authentifizierungsheadern übertragen. Fehlertexte des Anbieters werden nicht ungeprüft angezeigt. Downloads von externen Medienadressen enthalten keine API-Authentifizierung, Cookies oder Client-Authentifizierung und folgen keinen Weiterleitungen. Downloadadressen müssen HTTPS und öffentliche DNS- oder IP-Ziele verwenden. Lokale Ziele und ungewöhnliche Ports werden abgelehnt. Es gelten 30 MiB pro Bild, 64 MiB pro MP3 und 512 MiB pro Video mit der oben genannten Ausnahme für Lip-Sync. Unvollständige Downloads werden gelöscht. Neue Medienverzeichnisse erhalten unter POSIX Modus `0700`, Mediendateien schon bei der Erstellung Modus `0600`, unabhängig von der umask.
