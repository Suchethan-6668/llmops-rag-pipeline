package com.llmops.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.llmops.config.AppProperties;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.service.UserService;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component
@RequiredArgsConstructor
public class JwtAuthFilter extends OncePerRequestFilter {

    private final UserService userService;
    private final AppProperties props;
    private final ObjectMapper objectMapper;

    @Override
    protected void doFilterInternal(
            HttpServletRequest request, HttpServletResponse response, FilterChain filterChain)
            throws ServletException, IOException {
        String path = request.getRequestURI();
        if (isPublic(path)) {
            filterChain.doFilter(request, response);
            return;
        }
        try {
            String auth = request.getHeader(HttpHeaders.AUTHORIZATION);
            UserEntity user = userService.resolveCurrentUser(auth);
            var authentication = new UsernamePasswordAuthenticationToken(
                    user, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
            SecurityContextHolder.getContext().setAuthentication(authentication);
            filterChain.doFilter(request, response);
        } catch (ApiException ex) {
            SecurityContextHolder.clearContext();
            response.setStatus(ex.getStatus().value());
            response.setContentType(MediaType.APPLICATION_JSON_VALUE);
            objectMapper.writeValue(response.getWriter(), Map.of("detail", ex.getMessage()));
        }
    }

    private boolean isPublic(String path) {
        if (path.equals("/")
                || path.equals("/health")
                || path.equals("/actuator/health")
                || path.equals("/actuator/info")
                || path.startsWith("/actuator/health/")) {
            return true;
        }
        if (props.swaggerPublic()
                && (path.startsWith("/v3/api-docs")
                        || path.startsWith("/swagger-ui")
                        || path.equals("/swagger-ui.html"))) {
            return true;
        }
        return false;
    }
}
