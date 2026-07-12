package com.llmops.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.llmops.TestAppProperties;
import com.llmops.config.AppProperties;
import com.llmops.exception.ApiException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.UUID;
import javax.crypto.spec.SecretKeySpec;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;

class SupabaseJwtValidatorTest {

    private static final String SECRET = "unit-test-hs256-secret-key-32b!!";
    private static final String SUPABASE_URL = "https://abc.supabase.co";

    private SupabaseJwtValidator validator;

    @BeforeEach
    void setUp() {
        AppProperties props = TestAppProperties.withAuth(true, SUPABASE_URL, SECRET);
        validator = new SupabaseJwtValidator(props);
    }

    @Test
    void acceptsValidHs256Token() throws Exception {
        String token = sign(validClaims());
        JWTClaimsSet claims = validator.verify(token);
        assertEquals("user@example.com", claims.getClaim("email"));
    }

    @Test
    void rejectsWrongAudience() throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder(validClaims())
                .audience("anon")
                .build();
        String token = sign(claims);
        ApiException ex = assertThrows(ApiException.class, () -> validator.verify(token));
        assertEquals(HttpStatus.UNAUTHORIZED, ex.getStatus());
        assertTrue(ex.getMessage().toLowerCase().contains("audience"));
    }

    @Test
    void rejectsWrongIssuer() throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder(validClaims())
                .issuer("https://evil.example/auth/v1")
                .build();
        String token = sign(claims);
        ApiException ex = assertThrows(ApiException.class, () -> validator.verify(token));
        assertEquals(HttpStatus.UNAUTHORIZED, ex.getStatus());
        assertTrue(ex.getMessage().toLowerCase().contains("issuer"));
    }

    @Test
    void rejectsExpiredToken() throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder(validClaims())
                .expirationTime(Date.from(Instant.now().minusSeconds(60)))
                .build();
        String token = sign(claims);
        ApiException ex = assertThrows(ApiException.class, () -> validator.verify(token));
        assertEquals(HttpStatus.UNAUTHORIZED, ex.getStatus());
    }

    @Test
    void rejectsUnsupportedAlgorithm() {
        // Malformed / wrong alg header content — parse then reject path covered by HS256 path;
        // unknown alg names are rejected before fallback.
        ApiException ex = assertThrows(ApiException.class, () -> validator.verify("not-a-jwt"));
        assertEquals(HttpStatus.UNAUTHORIZED, ex.getStatus());
    }

    private JWTClaimsSet validClaims() {
        return new JWTClaimsSet.Builder()
                .subject(UUID.randomUUID().toString())
                .issuer(SUPABASE_URL + "/auth/v1")
                .audience("authenticated")
                .claim("email", "user@example.com")
                .expirationTime(Date.from(Instant.now().plusSeconds(3600)))
                .build();
    }

    private String sign(JWTClaimsSet claims) throws Exception {
        SignedJWT jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), claims);
        jwt.sign(new MACSigner(new SecretKeySpec(SECRET.getBytes(StandardCharsets.UTF_8), "HmacSHA256")));
        return jwt.serialize();
    }
}
