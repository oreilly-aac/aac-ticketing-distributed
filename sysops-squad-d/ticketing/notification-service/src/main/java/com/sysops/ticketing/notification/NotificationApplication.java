package com.sysops.ticketing.notification;

import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;

/** notification-service (Ticketing domain, placed WITHIN the Notification Quantum). */
@SpringBootApplication(scanBasePackages = "com.sysops.ticketing")
@EntityScan(basePackageClasses = Ticket.class)
@EnableJpaRepositories(basePackageClasses = TicketRepository.class)
public class NotificationApplication {

    public static void main(String[] args) {
        SpringApplication.run(NotificationApplication.class, args);
    }
}
