package com.llmops.controller;

import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

@Controller
public class DocsRedirectController {

    @GetMapping("/docs")
    public String redirectDocs() {
        return "redirect:/swagger-ui.html";
    }
}
