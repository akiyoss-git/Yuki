"""Синтез речи Windows в оперативной памяти для общего проигрывателя и мимики."""
import numpy as np


def synthesize(text, russian=False, cues=None):
    import comtypes
    from comtypes.client import CreateObject

    comtypes.CoInitialize()
    try:
        voice = CreateObject("SAPI.SpVoice")
        stream = CreateObject("SAPI.SpMemoryStream")
        from comtypes.gen.SpeechLib import SAFT24kHz16BitMono
        fmt = stream.Format
        fmt.Type = SAFT24kHz16BitMono
        stream.Format = fmt
        voice.AllowAudioOutputFormatChangesOnNextSet = False
        voice.AudioOutputStream = stream
        if russian:
            voices = voice.GetVoices("Language=419")
            if voices.Count:
                voice.Voice = voices.Item(0)
        source = None
        if cues is not None:
            from comtypes.gen import SpeechLib as sap
            try:
                # Очередь ISpEventSource позволяет прочитать метки после синтеза
                # без отдельного цикла COM-сообщений. Только числовые события.
                mask = sum(1 << i for i in (sap.SPEI_RESERVED1, sap.SPEI_RESERVED2,
                           sap.SPEI_WORD_BOUNDARY, sap.SPEI_VISEME))
                events = voice.QueryInterface(sap.ISpEventSource)
                events.SetInterest(mask, mask)
                source = events
            except (OSError, AttributeError, comtypes.COMError):
                pass
        voice.Speak(text, 0)
        raw = bytes(stream.GetData())
        if source is not None:
            while True:
                event, count = source.GetEvents(1)
                if not count:
                    break
                # Байты моно PCM16 → индекс сэмпла. -1 отмечает начало слова.
                shape = -1 if event.eEventId == sap.SPEI_WORD_BOUNDARY else event.lParam & 0xffff
                cues.append((event.ullAudioStreamOffset // 2, shape))
        if not raw:
            raise ValueError("SAPI вернула пустой звук")
        return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    finally:
        comtypes.CoUninitialize()
