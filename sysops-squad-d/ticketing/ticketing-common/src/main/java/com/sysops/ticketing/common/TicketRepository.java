package com.sysops.ticketing.common;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface TicketRepository extends JpaRepository<Ticket, String> {

    List<Ticket> findAllByOrderByReceivedAtDesc();

    List<Ticket> findByStatusOrderByReceivedAtDesc(String status);
}
