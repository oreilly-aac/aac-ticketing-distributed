package com.sysops.ticketing.common;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.OffsetDateTime;

/** A record of a (stubbed) email the Notification service sent. Lives in ticketing-db. */
@Entity
@Table(name = "notifications")
public class Notification {

    public static final String CUSTOMER_EMAIL = "CUSTOMER_EMAIL";
    public static final String EXPERT_DEVICE = "EXPERT_DEVICE";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "ticket_key", nullable = false)
    private String ticketKey;

    @Column(nullable = false)
    private String kind;

    @Column(nullable = false)
    private String recipient;

    @Column(nullable = false)
    private String subject;

    @Column(nullable = false)
    private String body;

    @Column(name = "sent_at", nullable = false)
    private OffsetDateTime sentAt = OffsetDateTime.now();

    protected Notification() {
    }

    public Notification(String ticketKey, String kind, String recipient, String subject, String body) {
        this.ticketKey = ticketKey;
        this.kind = kind;
        this.recipient = recipient;
        this.subject = subject;
        this.body = body;
    }

    public Long getId() {
        return id;
    }

    public String getTicketKey() {
        return ticketKey;
    }

    public String getKind() {
        return kind;
    }

    public String getRecipient() {
        return recipient;
    }

    public String getSubject() {
        return subject;
    }

    public String getBody() {
        return body;
    }

    public OffsetDateTime getSentAt() {
        return sentAt;
    }
}
