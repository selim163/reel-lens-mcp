# 2026-12-11, invalid values in saved transcripts

- Check the JSON against the existing transcript dataclasses before rendering. Missing segments and empty segments have different meanings. The offline tests verify that damaged entries trigger one new transcription and the repaired file is reused.
- Validate the serialized JSON before writing, with the same rules as on read. Log and skip an invalid entry without losing the completed result.

- Measured: The review found nine failures on main, a matching read of a 0.5.0 cache and a passing lowest-version job with Pydantic 2.12.0. With three more cases, all 12 invalid entries failed on 0.5.1. A recogniser returning a 2.0 to 1.5 s segment wrote an unreadable entry before the fix. The new writer skips it, logs no transcript text and still returns the result. All 16 focused checks passed.
- Not tested: A live recogniser producing invalid values or a cache shared by concurrently running versions.
- Open: Unknown fields deliberately cause a cache miss. An older reader may need to transcribe again when a newer writer adds fields.
