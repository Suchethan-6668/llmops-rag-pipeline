# IntelliJ IDEA — spring-ai-backend

## Open the correct module

Open **`spring-ai-backend/`** as the project root (the folder that contains `pom.xml`), not the parent `llmops/` repo.

If you opened `llmops/` instead, use **File → New → Module from Existing Sources** and select `spring-ai-backend/pom.xml`, then reload Maven.

## Fix missing Chroma / Spring AI classes on the classpath

Symptom at run time:

```text
ClassNotFoundException: org.springframework.ai.chroma.vectorstore.ChromaApi
```

or at compile time:

```text
package org.springframework.ai.vectorstore.chroma.autoconfigure does not exist
```

### Steps

1. **Maven tool window** → click **Reload All Maven Projects** (refresh icon).
2. Wait until indexing finishes.
3. Under **External Libraries**, confirm you see:
   - `spring-ai-chroma-store-1.1.8.jar`
   - `spring-ai-autoconfigure-vector-store-chroma-1.1.8.jar`
4. **Settings → Build, Execution, Deployment → Build Tools → Maven → Runner**
   - Enable **Delegate IDE build/run actions to Maven** (recommended).
5. **Build → Rebuild Project**
6. If still broken: **File → Invalidate Caches → Invalidate and Restart**

## Recommended run configuration

Use the included Maven run config:

- **Run → spring-ai-backend [spring-boot:run]**

Or from the terminal:

```bash
cd spring-ai-backend
./mvnw spring-boot:run
```

## JDK

Use **Java 21** (Project SDK and Maven runner JDK).

## Environment

`DotenvLoader` reads the repo root `.env` automatically. Ensure `GEMINI_API_KEY` / `GOOGLE_API_KEY` and `DATABASE_URL` are set there.
