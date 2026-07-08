package com.llmops.repository;

import com.llmops.entity.UserEntity;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface UserRepository extends JpaRepository<UserEntity, UUID> {
    Optional<UserEntity> findByEmail(String email);

    Optional<UserEntity> findBySupabaseUserId(String supabaseUserId);

    Optional<UserEntity> findFirstByOrderByCreatedAtAsc();
}
