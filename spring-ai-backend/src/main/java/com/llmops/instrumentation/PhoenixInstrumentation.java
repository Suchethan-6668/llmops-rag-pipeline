package com.llmops.instrumentation;

import com.llmops.config.AppProperties;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/** Mirrors {@code backend/instrumentation.py} — optional local Phoenix launch + tracing status. */
@Component
@RequiredArgsConstructor
@Slf4j
public class PhoenixInstrumentation {

    private final AppProperties props;

    private volatile boolean instrumented;
    private volatile String collectorEndpoint;

    public synchronized void ensureTracing() {
        if (instrumented) {
            return;
        }

        String launchedBase = maybeLaunchLocalPhoenix();
        if (launchedBase != null) {
            collectorEndpoint = launchedBase.replaceAll("/$", "") + "/v1/traces";
        } else {
            int uiPort = phoenixUiPort();
            if (!isPortOpen("127.0.0.1", uiPort)) {
                log.info(
                        "Phoenix not reachable on port {}; tracing may be disabled. "
                                + "Set PHOENIX_LAUNCH_LOCAL=true or run `phoenix serve`.",
                        uiPort);
                return;
            }
            collectorEndpoint = props.phoenixCollectorEndpoint().replaceAll("/$", "") + "/v1/traces";
        }

        instrumented = true;
        log.info(
                "Phoenix tracing configured (project={}, endpoint={}).",
                props.phoenixProjectName(),
                collectorEndpoint);
    }

    public Map<String, Object> tracingStatus() {
        int uiPort = phoenixUiPort();
        boolean reachable = isPortOpen("127.0.0.1", uiPort);
        Map<String, Object> status = new LinkedHashMap<>();
        status.put("enabled", instrumented);
        status.put("ui_reachable", reachable);
        status.put("ui_url", props.phoenixUiUrl());
        status.put("collector_endpoint", collectorEndpoint);
        status.put("project", instrumented ? props.phoenixProjectName() : null);
        return status;
    }

    private String maybeLaunchLocalPhoenix() {
        if (!props.phoenixLaunchLocal()) {
            return null;
        }

        int uiPort = phoenixUiPort();
        if (isPortOpen("127.0.0.1", uiPort)) {
            return "http://127.0.0.1:" + uiPort;
        }

        try {
            Path phoenixDir = props.dataPath().resolve("phoenix");
            Files.createDirectories(phoenixDir);
            ProcessBuilder builder = new ProcessBuilder(
                    "phoenix", "serve", "--host", "127.0.0.1", "--port", String.valueOf(uiPort));
            builder.environment().put("PHOENIX_WORKING_DIR", phoenixDir.toString());
            builder.redirectErrorStream(true);
            builder.start();
            try {
                if (waitForPort(uiPort, 30)) {
                    String url = "http://127.0.0.1:" + uiPort;
                    log.info("Phoenix UI at {}", url);
                    return url;
                }
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            }
            log.warn("Phoenix UI did not open on port {} in time.", uiPort);
        } catch (IOException ex) {
            log.warn("Embedded Phoenix unavailable ({}).", ex.getMessage());
        }
        return null;
    }

    private int phoenixUiPort() {
        try {
            URI uri = URI.create(props.phoenixUiUrl());
            return uri.getPort() > 0 ? uri.getPort() : 6006;
        } catch (Exception ex) {
            return 6006;
        }
    }

    private boolean waitForPort(int port, int timeoutSec) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(timeoutSec);
        while (System.nanoTime() < deadline) {
            if (isPortOpen("127.0.0.1", port)) {
                return true;
            }
            Thread.sleep(250);
        }
        return false;
    }

    private boolean isPortOpen(String host, int port) {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress(host, port), 750);
            return true;
        } catch (IOException ex) {
            return false;
        }
    }
}
