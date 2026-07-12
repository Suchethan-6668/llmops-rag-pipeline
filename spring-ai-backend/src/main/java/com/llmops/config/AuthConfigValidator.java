package com.llmops.config;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * Fail closed: {@code AUTH_REQUIRED=true} without Supabase credentials must abort startup instead
 * of silently treating every request as the local default user.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
@RequiredArgsConstructor
@Slf4j
public class AuthConfigValidator implements ApplicationRunner {

    private final AppProperties props;

    @Override
    public void run(ApplicationArguments args) {
        if (!props.authRequired()) {
            log.warn(
                    "AUTH_REQUIRED=false — authentication is disabled; all requests use the local default user.");
            return;
        }
        if (!props.hasSupabaseAuthConfig()) {
            throw new IllegalStateException(
                    "AUTH_REQUIRED=true but neither SUPABASE_URL nor SUPABASE_JWT_SECRET is set. "
                            + "Configure Supabase auth, or set AUTH_REQUIRED=false for local-only mode.");
        }
        log.info("Authentication enabled (Supabase JWT verification).");
    }
}
