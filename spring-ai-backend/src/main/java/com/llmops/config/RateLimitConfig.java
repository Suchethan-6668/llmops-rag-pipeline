package com.llmops.config;

import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/** Mirrors FastAPI slowapi limits: 30/min chat, 5/min upload. Keys by authenticated user when possible. */
@Configuration
@RequiredArgsConstructor
public class RateLimitConfig implements WebMvcConfigurer {

    private final AppProperties props;
    private final Map<String, Deque<Long>> chatWindows = new ConcurrentHashMap<>();
    private final Map<String, Deque<Long>> uploadWindows = new ConcurrentHashMap<>();

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
                    @Override
                    public boolean preHandle(
                            HttpServletRequest request, HttpServletResponse response, Object handler) {
                        String path = request.getRequestURI();
                        String method = request.getMethod();
                        if (!"POST".equalsIgnoreCase(method)) {
                            return true;
                        }
                        String client = clientKey(request);
                        if (path.matches(".*/threads/[^/]+/messages")) {
                            return allow(chatWindows, client, 30);
                        }
                        if (path.endsWith("/documents/upload")) {
                            return allow(uploadWindows, client, 5);
                        }
                        return true;
                    }
                })
                .addPathPatterns("/threads/**", "/documents/**");
    }

    private boolean allow(Map<String, Deque<Long>> windows, String client, int perMinute) {
        long now = System.currentTimeMillis();
        long windowStart = now - 60_000L;
        Deque<Long> timestamps = windows.computeIfAbsent(client, key -> new ArrayDeque<>());
        synchronized (timestamps) {
            while (!timestamps.isEmpty() && timestamps.peekFirst() < windowStart) {
                timestamps.removeFirst();
            }
            if (timestamps.size() >= perMinute) {
                throw new ApiException(HttpStatus.TOO_MANY_REQUESTS, "Rate limit exceeded. Try again later.");
            }
            timestamps.addLast(now);
        }
        return true;
    }

    private String clientKey(HttpServletRequest request) {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof UserEntity user) {
            return "user:" + user.getId();
        }
        if (props.trustForwardedHeaders()) {
            String forwarded = request.getHeader("X-Forwarded-For");
            if (forwarded != null && !forwarded.isBlank()) {
                return "ip:" + forwarded.split(",")[0].trim();
            }
        }
        String remote = request.getRemoteAddr();
        return "ip:" + (remote == null ? "unknown" : remote);
    }
}
