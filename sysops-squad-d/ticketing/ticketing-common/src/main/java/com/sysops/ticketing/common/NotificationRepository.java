package com.sysops.ticketing.common;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface NotificationRepository extends JpaRepository<Notification, Long> {

    List<Notification> findByTicketKeyOrderBySentAtAsc(String ticketKey);

    List<Notification> findTop100ByOrderBySentAtDesc();
}
