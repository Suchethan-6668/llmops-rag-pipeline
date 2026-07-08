package com.llmops.config;

import com.llmops.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@RequiredArgsConstructor
public class StartupConfig {

    private final UserService userService;
    private final AppProperties props;

    @Bean
    ApplicationRunner ensureDefaultUser() {
        return args -> {
            if (!props.authEnabled()) {
                userService.getOrCreateDefaultUser();
            }
        };
    }
}
