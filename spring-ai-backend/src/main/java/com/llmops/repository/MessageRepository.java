package com.llmops.repository;

import com.llmops.entity.MessageEntity;
import java.util.List;
import java.util.UUID;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

public interface MessageRepository extends JpaRepository<MessageEntity, UUID> {
    List<MessageEntity> findByThreadIdOrderByCreatedAtAsc(UUID threadId);

    List<MessageEntity> findByThreadIdOrderByCreatedAtDesc(UUID threadId, Pageable pageable);
}
