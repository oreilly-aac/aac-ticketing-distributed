package com.sysops.ticketing.common;

/** The "expert assigned" message published by assignment-service (Ticketing domain). */
public record ExpertAssignedMessage(
        String ticketKey,
        String customerId,
        String customerName,
        String customerEmail,
        String description,
        String location,
        String expertId,
        String expertName,
        String expertEmail,
        String status,
        String assignedAt) {
}
