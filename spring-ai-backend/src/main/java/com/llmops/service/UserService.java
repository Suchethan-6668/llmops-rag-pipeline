package com.llmops.service;

import com.llmops.config.AppProperties;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.repository.UserRepository;
import com.llmops.security.SupabaseJwtValidator;
import com.nimbusds.jwt.JWTClaimsSet;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Slf4j
public class UserService {

    private static final String UNUSED_PASSWORD_HASH =
            "$2b$12$llmops.local.user.no.login.required.placeholder.hash";

    private final UserRepository userRepository;
    private final AppProperties props;
    private final SupabaseJwtValidator jwtValidator;

    @Transactional
    public UserEntity resolveCurrentUser(String authorizationHeader) {
        if (!props.authEnabled()) {
            return getOrCreateDefaultUser();
        }
        if (authorizationHeader == null || !authorizationHeader.toLowerCase().startsWith("bearer ")) {
            throw new ApiException(
                    HttpStatus.UNAUTHORIZED, "Not authenticated. Sign in and retry.");
        }
        String token = authorizationHeader.substring(7).trim();
        JWTClaimsSet claims = jwtValidator.verify(token);
        String sub = claims.getSubject();
        try {
            UUID.fromString(sub);
        } catch (IllegalArgumentException ex) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid token: malformed user id.");
        }
        String email = String.valueOf(claims.getClaim("email"));
        String displayName = SupabaseJwtValidator.displayNameFromClaims(claims);
        return getOrCreateSupabaseUser(sub, email, displayName);
    }

    @Transactional
    public UserEntity getOrCreateDefaultUser() {
        return userRepository
                .findByEmail(props.defaultUserEmail())
                .or(() -> userRepository.findFirstByOrderByCreatedAtAsc())
                .orElseGet(() -> {
                    UserEntity user = new UserEntity();
                    user.setEmail(props.defaultUserEmail());
                    user.setHashedPassword(UNUSED_PASSWORD_HASH);
                    user.setDisplayName(props.defaultUserDisplayName());
                    user.setActive(true);
                    return userRepository.save(user);
                });
    }

    @Transactional
    public UserEntity getOrCreateSupabaseUser(String supabaseUserId, String email, String displayName) {
        return userRepository
                .findBySupabaseUserId(supabaseUserId)
                .map(user -> {
                    if (email != null && !email.equals(user.getEmail())) {
                        user.setEmail(email);
                    }
                    if (displayName != null && !displayName.equals(user.getDisplayName())) {
                        user.setDisplayName(displayName);
                    }
                    return user;
                })
                .or(() -> userRepository.findByEmail(email).map(user -> {
                    user.setSupabaseUserId(supabaseUserId);
                    if (displayName != null && (user.getDisplayName() == null || user.getDisplayName().isBlank())) {
                        user.setDisplayName(displayName);
                    }
                    return user;
                }))
                .orElseGet(() -> {
                    UserEntity user = new UserEntity();
                    user.setEmail(email);
                    user.setSupabaseUserId(supabaseUserId);
                    user.setHashedPassword(UNUSED_PASSWORD_HASH);
                    user.setDisplayName(displayName != null ? displayName : email.split("@")[0]);
                    user.setActive(true);
                    return userRepository.save(user);
                });
    }
}
