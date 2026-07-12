package com.llmops.service.rag;

import com.llmops.config.AppProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chroma.vectorstore.ChromaApi;
import org.springframework.ai.chroma.vectorstore.ChromaApi.GetEmbeddingResponse;
import org.springframework.ai.chroma.vectorstore.ChromaApi.GetEmbeddingsRequest;
import org.springframework.ai.chroma.vectorstore.ChromaApi.QueryRequest;
import org.springframework.ai.chroma.vectorstore.ChromaVectorStore;
import org.springframework.ai.document.Document;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.vectorstore.SimpleVectorStore;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

/**
 * Per-user vector index. Uses ChromaDB when {@code llmops.vector-store-type=chroma}, otherwise
 * file-backed {@link SimpleVectorStore} (mirrors Python's per-user Chroma collections).
 */
@Component
@Slf4j
public class UserVectorStoreRegistry {

    private static final String CHROMA_TENANT = "SpringAiTenant";
    private static final String CHROMA_DATABASE = "SpringAiDatabase";

    private final EmbeddingModel embeddingModel;
    private final AppProperties props;
    private final ObjectMapper objectMapper;
    private final ChromaApi chromaApi;

    private final Map<String, HeldStore> stores = new ConcurrentHashMap<>();
    private final Set<String> initializedUsers = ConcurrentHashMap.newKeySet();

    public UserVectorStoreRegistry(
            EmbeddingModel embeddingModel,
            AppProperties props,
            ObjectMapper objectMapper,
            @Autowired(required = false) ChromaApi chromaApi) {
        this.embeddingModel = embeddingModel;
        this.props = props;
        this.objectMapper = objectMapper;
        this.chromaApi = chromaApi;
    }

    public HeldStore get(String userId) {
        initializedUsers.add(userId);
        return stores.computeIfAbsent(userId, this::loadOrCreate);
    }

    public int activeUserCount() {
        return initializedUsers.size();
    }

    public int documentCount(String userId) {
        HeldStore held = stores.get(userId);
        if (held != null) {
            return held.size();
        }
        if (props.useChromaVectorStore() && chromaApi != null) {
            try {
                String collectionId = resolveCollectionId(userId);
                if (collectionId != null) {
                    Long count = chromaApi.countEmbeddings(CHROMA_TENANT, CHROMA_DATABASE, collectionId);
                    if (count != null) {
                        return count.intValue();
                    }
                }
            } catch (Exception ex) {
                log.debug("Chroma count unavailable for {}: {}", userId, ex.getMessage());
            }
        }
        return 0;
    }

    public VectorStore vectorStore(String userId) {
        return get(userId).vectorStore();
    }

    public String backendName() {
        return props.useChromaVectorStore() && chromaApi != null ? "ChromaDB" : "SimpleVectorStore";
    }

    public synchronized void save(String userId) {
        HeldStore held = stores.get(userId);
        if (held == null) {
            return;
        }
        try {
            Files.createDirectories(catalogFile(userId).getParent());
            writeCatalog(userId, held.catalog());
            if (!held.chromaBacked()) {
                held.simpleVectorStore().save(vectorFile(userId).toFile());
            }
        } catch (Exception ex) {
            log.warn("Failed to persist vector store for {}: {}", userId, ex.getMessage());
        }
    }

    public synchronized void purgeUser(String userId) {
        stores.remove(userId);
        initializedUsers.remove(userId);
        if (chromaApi != null) {
            try {
                chromaApi.deleteCollection(CHROMA_TENANT, CHROMA_DATABASE, props.userChromaCollection(userId));
            } catch (Exception ex) {
                log.warn("Could not delete Chroma collection for {}: {}", userId, ex.getMessage());
            }
        }
        try {
            Files.deleteIfExists(vectorFile(userId));
            Files.deleteIfExists(catalogFile(userId));
        } catch (IOException ex) {
            log.warn("Failed to delete vector files for {}: {}", userId, ex.getMessage());
        }
    }

    private HeldStore loadOrCreate(String userId) {
        List<Document> catalog = loadCatalog(userId);
        if (props.useChromaVectorStore() && chromaApi != null) {
            try {
                String collectionName = props.userChromaCollection(userId);
                // initializeImmediately(true) ensures collectionId is resolved before upsert (Chroma v2 API).
                ChromaVectorStore chromaStore = ChromaVectorStore.builder(chromaApi, embeddingModel)
                        .tenantName(CHROMA_TENANT)
                        .databaseName(CHROMA_DATABASE)
                        .collectionName(collectionName)
                        .initializeSchema(true)
                        .initializeImmediately(true)
                        .build();
                if (catalog.isEmpty()) {
                    catalog = hydrateCatalogFromChroma(userId);
                    if (!catalog.isEmpty()) {
                        writeCatalogQuietly(userId, catalog);
                    }
                }
                log.debug(
                        "Using Chroma collection '{}' for user {} ({} chunks in catalog)",
                        collectionName,
                        userId,
                        catalog.size());
                return new HeldStore(chromaStore, catalog, true);
            } catch (Exception ex) {
                if (props.chromaRequireAvailable()) {
                    throw new IllegalStateException(
                            "Chroma unavailable for user "
                                    + userId
                                    + " and chroma-require-available=true: "
                                    + ex.getMessage(),
                            ex);
                }
                log.warn(
                        "Chroma unavailable for user {} ({}). Falling back to SimpleVectorStore.",
                        userId,
                        ex.getMessage());
            }
        }

        return loadSimpleStore(userId, catalog);
    }

    private List<Document> hydrateCatalogFromChroma(String userId) {
        List<Document> catalog = new ArrayList<>();
        try {
            String collectionId = resolveCollectionId(userId);
            if (collectionId == null) {
                return catalog;
            }
            GetEmbeddingsRequest request = new GetEmbeddingsRequest(
                    null,
                    null,
                    null,
                    null,
                    List.of(QueryRequest.Include.DOCUMENTS, QueryRequest.Include.METADATAS));
            GetEmbeddingResponse response =
                    chromaApi.getEmbeddings(CHROMA_TENANT, CHROMA_DATABASE, collectionId, request);
            if (response == null || response.ids() == null) {
                return catalog;
            }
            for (int i = 0; i < response.ids().size(); i++) {
                String id = response.ids().get(i);
                String text = response.documents() != null && i < response.documents().size()
                        ? response.documents().get(i)
                        : "";
                Map<String, Object> meta = new HashMap<>();
                if (response.metadata() != null && i < response.metadata().size()) {
                    Map<String, String> raw = response.metadata().get(i);
                    if (raw != null) {
                        meta.putAll(raw);
                    }
                }
                catalog.add(new Document(id, text == null ? "" : text, meta));
            }
            log.info("Hydrated {} chunks from Chroma collection for user {}", catalog.size(), userId);
        } catch (Exception ex) {
            log.warn("Could not hydrate catalog from Chroma for {}: {}", userId, ex.getMessage());
        }
        return catalog;
    }

    private String resolveCollectionId(String userId) {
        var collection = chromaApi.getCollection(
                CHROMA_TENANT, CHROMA_DATABASE, props.userChromaCollection(userId));
        return collection != null ? collection.id() : null;
    }

    private HeldStore loadSimpleStore(String userId, List<Document> catalog) {
        SimpleVectorStore store = SimpleVectorStore.builder(embeddingModel).build();
        Path vf = vectorFile(userId);
        if (Files.exists(vf)) {
            try {
                store.load(vf.toFile());
            } catch (Exception ex) {
                log.warn("Could not load vector store for {}: {}", userId, ex.getMessage());
            }
        }
        return new HeldStore(store, catalog, false);
    }

    private List<Document> loadCatalog(String userId) {
        List<Document> catalog = new ArrayList<>();
        Path cf = catalogFile(userId);
        if (!Files.exists(cf)) {
            return catalog;
        }
        try {
            List<Map<String, Object>> raw = objectMapper.readValue(cf.toFile(), new TypeReference<>() {});
            for (Map<String, Object> entry : raw) {
                String id = String.valueOf(entry.get("id"));
                String text = String.valueOf(entry.getOrDefault("text", ""));
                @SuppressWarnings("unchecked")
                Map<String, Object> meta = (Map<String, Object>) entry.getOrDefault("metadata", Map.of());
                catalog.add(new Document(id, text, meta));
            }
        } catch (Exception ex) {
            log.warn("Could not load catalog for {}: {}", userId, ex.getMessage());
        }
        return catalog;
    }

    private void writeCatalogQuietly(String userId, List<Document> catalog) {
        try {
            Files.createDirectories(catalogFile(userId).getParent());
            writeCatalog(userId, catalog);
        } catch (IOException ex) {
            log.warn("Could not persist hydrated catalog for {}: {}", userId, ex.getMessage());
        }
    }

    private void writeCatalog(String userId, List<Document> catalog) throws IOException {
        List<Map<String, Object>> serializable = new ArrayList<>();
        for (Document d : catalog) {
            Map<String, Object> entry = new java.util.LinkedHashMap<>();
            entry.put("id", d.getId());
            entry.put("text", d.getText());
            entry.put("metadata", d.getMetadata());
            serializable.add(entry);
        }
        objectMapper.writerWithDefaultPrettyPrinter().writeValue(catalogFile(userId).toFile(), serializable);
    }

    private Path vectorFile(String userId) {
        return props.chromaPath().resolve(props.userChromaCollection(userId) + ".json");
    }

    private Path catalogFile(String userId) {
        return props.chromaPath().resolve(props.userChromaCollection(userId) + ".catalog.json");
    }

    public static final class HeldStore {
        private final VectorStore vectorStore;
        private final List<Document> catalog;
        private final boolean chromaBacked;

        public HeldStore(VectorStore vectorStore, List<Document> catalog, boolean chromaBacked) {
            this.vectorStore = vectorStore;
            this.catalog = catalog;
            this.chromaBacked = chromaBacked;
        }

        public VectorStore vectorStore() {
            return vectorStore;
        }

        public SimpleVectorStore simpleVectorStore() {
            return (SimpleVectorStore) vectorStore;
        }

        public boolean chromaBacked() {
            return chromaBacked;
        }

        public List<Document> catalog() {
            return catalog;
        }

        public synchronized void add(List<Document> docs) {
            vectorStore.add(docs);
            catalog.addAll(docs);
        }

        public synchronized int deleteByFileName(String fileName) {
            List<Document> keep = new ArrayList<>();
            List<String> removeIds = new ArrayList<>();
            for (Document d : catalog) {
                Object name = d.getMetadata().get("file_name");
                if (fileName.equals(name)) {
                    removeIds.add(d.getId());
                } else {
                    keep.add(d);
                }
            }
            if (removeIds.isEmpty()) {
                return 0;
            }
            vectorStore.delete(removeIds);
            catalog.clear();
            catalog.addAll(keep);
            return removeIds.size();
        }

        public synchronized int size() {
            return catalog.size();
        }
    }
}
