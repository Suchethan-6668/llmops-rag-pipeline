package com.llmops.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.llmops.TestAppProperties;
import com.llmops.config.AppProperties;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.repository.UserRepository;
import com.llmops.security.SupabaseJwtValidator;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;

@ExtendWith(MockitoExtension.class)
class UserServiceTest {

    @Mock
    private UserRepository userRepository;

    @Mock
    private SupabaseJwtValidator jwtValidator;

    private UserService userService;

    @BeforeEach
    void setUp() {
        AppProperties props = TestAppProperties.withAuth(true, "https://abc.supabase.co", "secret");
        userService = new UserService(userRepository, props, jwtValidator);
    }

    @Test
    void rejectsInactiveSupabaseUser() {
        String sub = UUID.randomUUID().toString();
        UserEntity inactive = new UserEntity();
        inactive.setId(UUID.randomUUID());
        inactive.setEmail("deleted@x");
        inactive.setSupabaseUserId(sub);
        inactive.setActive(false);

        when(userRepository.findBySupabaseUserId(sub)).thenReturn(Optional.of(inactive));

        ApiException ex = assertThrows(
                ApiException.class,
                () -> userService.getOrCreateSupabaseUser(sub, "user@example.com", "User"));
        assertEquals(HttpStatus.UNAUTHORIZED, ex.getStatus());
        verify(userRepository, never()).save(any());
    }

    @Test
    void refusesEmailTakeoverLinking() {
        String sub = UUID.randomUUID().toString();
        UserEntity existing = new UserEntity();
        existing.setId(UUID.randomUUID());
        existing.setEmail("user@example.com");
        existing.setActive(true);

        when(userRepository.findBySupabaseUserId(sub)).thenReturn(Optional.empty());
        when(userRepository.findByEmail("user@example.com")).thenReturn(Optional.of(existing));

        ApiException ex = assertThrows(
                ApiException.class,
                () -> userService.getOrCreateSupabaseUser(sub, "user@example.com", "User"));
        assertEquals(HttpStatus.CONFLICT, ex.getStatus());
    }
}
