package com.llmops.repository;

import com.llmops.entity.ThreadEntity;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ThreadRepository extends JpaRepository<ThreadEntity, UUID> {
    List<ThreadEntity> findByOwnerIdOrderByUpdatedAtDesc(UUID ownerId);

    Optional<ThreadEntity> findByIdAndOwnerId(UUID id, UUID ownerId);

    void deleteByOwnerId(UUID ownerId);
}
