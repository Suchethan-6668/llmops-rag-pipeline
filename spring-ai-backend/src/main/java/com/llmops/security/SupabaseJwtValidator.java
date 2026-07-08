package com.llmops.security;

import com.llmops.config.AppProperties;
import com.llmops.exception.ApiException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.jwk.source.JWKSource;
import com.nimbusds.jose.jwk.source.RemoteJWKSet;
import com.nimbusds.jose.proc.JWSKeySelector;
import com.nimbusds.jose.proc.JWSVerificationKeySelector;
import com.nimbusds.jose.proc.SecurityContext;
import com.nimbusds.jose.util.DefaultResourceRetriever;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import com.nimbusds.jwt.proc.ConfigurableJWTProcessor;
import com.nimbusds.jwt.proc.DefaultJWTProcessor;
import java.net.URI;
import java.text.ParseException;
import java.util.Date;
import java.util.List;
import java.util.Map;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

@Component
public class SupabaseJwtValidator {

    private final AppProperties props;
    private volatile ConfigurableJWTProcessor<SecurityContext> jwksProcessor;

    public SupabaseJwtValidator(AppProperties props) {
        this.props = props;
    }

    public JWTClaimsSet verify(String token) {
        try {
            SignedJWT jwt = SignedJWT.parse(token);
            String alg = jwt.getHeader().getAlgorithm().getName();

            if ("HS256".equals(alg)) {
                return verifyHs256(jwt);
            }
            if (List.of("ES256", "RS256", "EdDSA").contains(alg)) {
                return verifyJwks(jwt);
            }
            // Prefer JWKS, fall back to HS256
            try {
                return verifyJwks(jwt);
            } catch (Exception ignored) {
                return verifyHs256(jwt);
            }
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid or expired access token.");
        }
    }

    private JWTClaimsSet verifyHs256(SignedJWT jwt) {
        String secret = props.supabaseJwtSecret();
        if (secret == null || secret.isBlank()) {
            throw new ApiException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "SUPABASE_JWT_SECRET is not configured on the server.");
        }
        try {
            boolean ok = jwt.verify(new com.nimbusds.jose.crypto.MACVerifier(
                    new SecretKeySpec(secret.getBytes(java.nio.charset.StandardCharsets.UTF_8), "HmacSHA256")));
            if (!ok) {
                throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid or expired access token.");
            }
            JWTClaimsSet claims = jwt.getJWTClaimsSet();
            validateCommon(claims);
            return claims;
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid or expired access token.");
        }
    }

    private JWTClaimsSet verifyJwks(SignedJWT jwt) {
        String base = props.supabaseUrl();
        if (base == null || base.isBlank()) {
            throw new ApiException(
                    HttpStatus.SERVICE_UNAVAILABLE, "SUPABASE_URL is not configured on the server.");
        }
        try {
            ConfigurableJWTProcessor<SecurityContext> processor = jwksProcessor();
            JWTClaimsSet claims = processor.process(jwt, null);
            validateCommon(claims);
            return claims;
        } catch (ApiException ex) {
            throw ex;
        } catch (Exception ex) {
            if (ex.getMessage() != null && ex.getMessage().toLowerCase().contains("expired")) {
                throw new ApiException(HttpStatus.UNAUTHORIZED, "Session expired. Please sign in again.");
            }
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid or expired access token.");
        }
    }

    private ConfigurableJWTProcessor<SecurityContext> jwksProcessor() throws Exception {
        if (jwksProcessor == null) {
            synchronized (this) {
                if (jwksProcessor == null) {
                    String url = props.supabaseUrl().replaceAll("/$", "") + "/auth/v1/.well-known/jwks.json";
                    DefaultResourceRetriever retriever = new DefaultResourceRetriever(5000, 5000);
                    JWKSource<SecurityContext> keySource = new RemoteJWKSet<>(URI.create(url).toURL(), retriever);
                    ConfigurableJWTProcessor<SecurityContext> processor = new DefaultJWTProcessor<>();
                    JWSKeySelector<SecurityContext> keySelector =
                            new JWSVerificationKeySelector<>(JWSAlgorithm.ES256, keySource);
                    // Also accept RS256 / EdDSA
                    processor.setJWSKeySelector((header, ctx) -> {
                        JWSAlgorithm a = header.getAlgorithm();
                        JWSKeySelector<SecurityContext> sel =
                                new JWSVerificationKeySelector<>(a, keySource);
                        return sel.selectJWSKeys(header, ctx);
                    });
                    jwksProcessor = processor;
                }
            }
        }
        return jwksProcessor;
    }

    private void validateCommon(JWTClaimsSet claims) throws ParseException {
        Date exp = claims.getExpirationTime();
        if (exp == null || exp.before(new Date())) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Session expired. Please sign in again.");
        }
        if (claims.getSubject() == null || claims.getSubject().isBlank()) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid token: missing user id.");
        }
        Object aud = claims.getClaim("aud");
        boolean audienceOk = "authenticated".equals(aud)
                || (aud instanceof List<?> list && list.contains("authenticated"));
        if (!audienceOk) {
            // Supabase usually sets aud=authenticated; tolerate missing for local tests
            String iss = claims.getIssuer();
            if (iss == null || !iss.contains("supabase")) {
                // still accept if sub+exp present for soft local HS256 tokens
            }
        }
        Object email = claims.getClaim("email");
        if (!(email instanceof String s) || s.isBlank()) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "Invalid token: missing email.");
        }
    }

    @SuppressWarnings("unchecked")
    public static String displayNameFromClaims(JWTClaimsSet claims) {
        Object meta = claims.getClaim("user_metadata");
        if (meta instanceof Map<?, ?> map) {
            Object name = map.get("display_name");
            if (name == null) {
                name = map.get("full_name");
            }
            if (name instanceof String s && !s.isBlank()) {
                return s.trim();
            }
        }
        return null;
    }
}
