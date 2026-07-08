package com.llmops.repository;

import com.llmops.entity.DocumentEntity;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;

public interface DocumentRepository extends JpaRepository<DocumentEntity, UUID> {
    @EntityGraph(attributePaths = "owner")
    List<DocumentEntity> findAll();

    List<DocumentEntity> findByOwnerIdOrderByCreatedAtDesc(UUID ownerId);

    Optional<DocumentEntity> findByIdAndOwnerId(UUID id, UUID ownerId);

    Optional<DocumentEntity> findByOwnerIdAndFilename(UUID ownerId, String filename);

    List<DocumentEntity> findByOwnerIdAndIdIn(UUID ownerId, Collection<UUID> ids);
}
