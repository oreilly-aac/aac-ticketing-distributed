package com.sysops.ticketing.common;

/**
 * Names of the broker resources the Ticket Assignment Saga uses. The Customer domain
 * (Python) declares the same names; both sides declare them idempotently.
 */
public final class Broker {

    public static final String EXCHANGE = "sysops.tickets";
    public static final String TICKET_CREATED = "ticket.created";
    public static final String EXPERT_ASSIGNED = "expert.assigned";

    private Broker() {
    }
}
