# 2026-12-11, invalid values in saved transcripts

- Check the JSON against the existing transcript dataclasses before rendering. Missing segments and empty segments have different meanings. The offline tests verify that damaged entries trigger one new transcription and the repaired file is reused.
