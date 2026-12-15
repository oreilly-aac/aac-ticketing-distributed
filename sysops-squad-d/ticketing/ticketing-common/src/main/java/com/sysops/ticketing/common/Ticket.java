package com.sysops.ticketing.common;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.OffsetDateTime;

/**
 * The Ticketing domain's view of a ticket. The ticket key is the shared correlation id
 * minted by the Customer domain; the same key identifies the customer's view in customer-db.
 */
@Entity
@Table(name = "tickets")
public class Ticket {

    public static final String RECEIVED = "RECEIVED";
    public static final String ASSIGNED = "ASSIGNED";
    public static final String UNASSIGNED = "UNASSIGNED";
    public static final String COMPLETE = "COMPLETE";

    @Id
    @Column(name = "ticket_key")
    private String ticketKey;

    @Column(name = "customer_id", nullable = false)
    private String customerId;

    @Column(name = "customer_name")
    private String customerName;

    @Column(name = "customer_email")
    private String customerEmail;

    @Column(nullable = false)
    private String description;

    private String location;

    @Column(nullable = false)
    private String status;

    @Column(name = "expert_id")
    private String expertId;

    @Column(name = "received_at", nullable = false)
    private OffsetDateTime receivedAt = OffsetDateTime.now();

    @Column(name = "assigned_at")
    private OffsetDateTime assignedAt;

    @Column(name = "completed_at")
    private OffsetDateTime completedAt;

    protected Ticket() {
    }

    public Ticket(String ticketKey, String customerId, String customerName, String customerEmail,
                  String description, String location) {
        this.ticketKey = ticketKey;
        this.customerId = customerId;
        this.customerName = customerName;
        this.customerEmail = customerEmail;
        this.description = description;
        this.location = location;
        this.status = RECEIVED;
    }

    public String getTicketKey() {
        return ticketKey;
    }

    public String getCustomerId() {
        return customerId;
    }

    public String getCustomerName() {
        return customerName;
    }

    public String getCustomerEmail() {
        return customerEmail;
    }

    public String getDescription() {
        return description;
    }

    public String getLocation() {
        return location;
    }

    public String getStatus() {
        return status;
    }

    public String getExpertId() {
        return expertId;
    }

    public OffsetDateTime getReceivedAt() {
        return receivedAt;
    }

    public OffsetDateTime getAssignedAt() {
        return assignedAt;
    }

    public OffsetDateTime getCompletedAt() {
        return completedAt;
    }

    public void assignTo(Expert expert) {
        this.expertId = expert.getId();
        this.status = ASSIGNED;
        this.assignedAt = OffsetDateTime.now();
    }

    public void markUnassigned() {
        this.expertId = null;
        this.status = UNASSIGNED;
    }

    public void complete() {
        this.status = COMPLETE;
        this.completedAt = OffsetDateTime.now();
    }
}
