package com.llmops.controller;

import com.llmops.config.AppProperties;
import com.llmops.dto.ApiDtos.MessageCreate;
import com.llmops.dto.ApiDtos.MessageCreateResponse;
import com.llmops.dto.ApiDtos.MessageResponse;
import com.llmops.dto.ApiDtos.ThreadCreate;
import com.llmops.dto.ApiDtos.ThreadResponse;
import com.llmops.dto.ApiDtos.ThreadUpdate;
import com.llmops.entity.DocumentEntity;
import com.llmops.entity.MessageEntity;
import com.llmops.entity.ThreadEntity;
import com.llmops.entity.UserEntity;
import com.llmops.exception.ApiException;
import com.llmops.repository.DocumentRepository;
import com.llmops.repository.MessageRepository;
import com.llmops.repository.ThreadRepository;
import com.llmops.service.rag.RagEngineService;
import com.llmops.service.rag.RagQueryResult;
import com.llmops.util.CurrentUser;
import jakarta.validation.Valid;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/threads")
@RequiredArgsConstructor
@Slf4j
public class ThreadController {

    private final ThreadRepository threadRepository;
    private final MessageRepository messageRepository;
    private final DocumentRepository documentRepository;
    private final RagEngineService ragEngine;
    private final AppProperties props;

    @GetMapping
    public List<ThreadResponse> listThreads() {
        UserEntity user = CurrentUser.require();
        return threadRepository.findByOwnerIdOrderByUpdatedAtDesc(user.getId()).stream()
                .map(this::toThread)
                .toList();
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public ThreadResponse createThread(@Valid @RequestBody(required = false) ThreadCreate payload) {
        UserEntity user = CurrentUser.require();
        ThreadEntity thread = new ThreadEntity();
        thread.setOwner(user);
        thread.setTitle(payload == null ? "New chat" : payload.title());
        threadRepository.save(thread);
        return toThread(thread);
    }

    @PatchMapping("/{threadId}")
    public ThreadResponse updateThread(
            @PathVariable UUID threadId, @Valid @RequestBody ThreadUpdate payload) {
        ThreadEntity thread = ownedThread(threadId);
        thread.setTitle(payload.title());
        threadRepository.save(thread);
        return toThread(thread);
    }

    @DeleteMapping("/{threadId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteThread(@PathVariable UUID threadId) {
        ThreadEntity thread = ownedThread(threadId);
        threadRepository.delete(thread);
    }

    @GetMapping("/{threadId}/messages")
    public List<MessageResponse> listMessages(@PathVariable UUID threadId) {
        ownedThread(threadId);
        return messageRepository.findByThreadIdOrderByCreatedAtAsc(threadId).stream()
                .map(this::toMessage)
                .toList();
    }

    @PostMapping("/{threadId}/messages")
    public MessageCreateResponse sendMessage(
            @PathVariable UUID threadId, @Valid @RequestBody MessageCreate payload) {
        UserEntity user = CurrentUser.require();
        ThreadEntity thread = ownedThread(threadId);

        boolean useHistory = payload.useHistory() == null || payload.useHistory();
        List<MessageEntity> history = List.of();
        if (useHistory) {
            List<MessageEntity> recent = messageRepository.findByThreadIdOrderByCreatedAtDesc(
                    threadId, PageRequest.of(0, props.chatHistoryLimit()));
            history = new ArrayList<>(recent);
            Collections.reverse(history);
        }

        String question = payload.content().trim();
        String ragQuestion = history.isEmpty() ? question : buildHistoryPrompt(history, question);

        List<String> documentFilenames = null;
        if (payload.documentIds() != null && !payload.documentIds().isEmpty()) {
            List<DocumentEntity> docs =
                    documentRepository.findByOwnerIdAndIdIn(user.getId(), payload.documentIds());
            if (docs.size() != payload.documentIds().size()) {
                throw new ApiException(
                        HttpStatus.BAD_REQUEST, "One or more selected documents were not found.");
            }
            documentFilenames = docs.stream().map(DocumentEntity::getFilename).toList();
        }

        RagQueryResult result;
        try {
            result = ragEngine.query(
                    ragQuestion,
                    payload.topK(),
                    user.getId().toString(),
                    threadId.toString(),
                    documentFilenames);
        } catch (IllegalArgumentException ex) {
            throw new ApiException(HttpStatus.BAD_REQUEST, ex.getMessage());
        } catch (Exception ex) {
            log.error("RAG query failed for thread {}", threadId, ex);
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "Query failed: " + ex.getMessage());
        }

        MessageEntity userMsg = new MessageEntity();
        userMsg.setThread(thread);
        userMsg.setUser(user);
        userMsg.setRole("user");
        userMsg.setContent(question);

        MessageEntity assistantMsg = new MessageEntity();
        assistantMsg.setThread(thread);
        assistantMsg.setUser(null);
        assistantMsg.setRole("assistant");
        assistantMsg.setContent(result.answer());
        assistantMsg.setContexts(result.contexts());

        messageRepository.save(userMsg);
        messageRepository.save(assistantMsg);
        thread.setUpdatedAt(Instant.now());
        threadRepository.save(thread);

        return new MessageCreateResponse(
                toMessage(userMsg),
                toMessage(assistantMsg),
                result.answer(),
                result.contexts(),
                result.sourceCount(),
                result.queryTrace(),
                result.validation());
    }

    private String buildHistoryPrompt(List<MessageEntity> history, String question) {
        StringBuilder sb = new StringBuilder("Previous conversation:\n");
        for (MessageEntity msg : history) {
            String speaker = "user".equals(msg.getRole()) ? "User" : "Assistant";
            sb.append(speaker).append(": ").append(msg.getContent()).append('\n');
        }
        sb.append("\nUser: ").append(question).append('\n');
        sb.append(
                "\nAnswer the user's latest question. Use prior conversation for context "
                        + "when relevant, and ground factual claims in the retrieved documents.");
        return sb.toString();
    }

    private ThreadEntity ownedThread(UUID threadId) {
        UserEntity user = CurrentUser.require();
        return threadRepository
                .findByIdAndOwnerId(threadId, user.getId())
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "Thread not found"));
    }

    private ThreadResponse toThread(ThreadEntity t) {
        return new ThreadResponse(
                t.getId().toString(),
                t.getTitle(),
                t.getCreatedAt().toString(),
                t.getUpdatedAt().toString());
    }

    private MessageResponse toMessage(MessageEntity m) {
        return new MessageResponse(
                m.getId().toString(),
                m.getRole(),
                m.getContent(),
                m.getContexts(),
                m.getCreatedAt().toString());
    }
}
