package com.sysops.ticketing.common;

/** The "ticket created" message published by ticket-creation-service (Customer domain). */
public record TicketCreatedMessage(
        String ticketKey,
        String customerId,
        String customerName,
        String customerEmail,
        String description,
        String location,
        String createdAt) {
}
