package com.llmops.config;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.llmops.TestAppProperties;
import org.junit.jupiter.api.Test;
import org.springframework.boot.DefaultApplicationArguments;

class AuthConfigValidatorTest {

    @Test
    void authRequiredWithoutSupabaseFailsStartup() {
        AppProperties props = TestAppProperties.withAuth(true, "", "");
        AuthConfigValidator validator = new AuthConfigValidator(props);
        assertThrows(
                IllegalStateException.class,
                () -> validator.run(new DefaultApplicationArguments(new String[] {})));
    }

    @Test
    void authRequiredWithSecretStarts() {
        AppProperties props = TestAppProperties.withAuth(true, "", "test-secret-at-least-32-chars-long!!");
        AuthConfigValidator validator = new AuthConfigValidator(props);
        assertDoesNotThrow(() -> validator.run(new DefaultApplicationArguments(new String[] {})));
        assertTrue(props.authEnabled());
        assertTrue(props.hasSupabaseAuthConfig());
    }

    @Test
    void authDisabledAllowsMissingSupabase() {
        AppProperties props = TestAppProperties.withAuth(false, "", "");
        AuthConfigValidator validator = new AuthConfigValidator(props);
        assertDoesNotThrow(() -> validator.run(new DefaultApplicationArguments(new String[] {})));
        assertFalse(props.authEnabled());
    }
}
