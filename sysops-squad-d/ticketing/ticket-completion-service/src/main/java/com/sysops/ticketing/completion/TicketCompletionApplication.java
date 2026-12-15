package com.sysops.ticketing.completion;

import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;

/** ticket-completion-service (Ticketing domain, Ticketing Quantum). Synchronous, no broker. */
@SpringBootApplication(scanBasePackages = "com.sysops.ticketing")
@EntityScan(basePackageClasses = Ticket.class)
@EnableJpaRepositories(basePackageClasses = TicketRepository.class)
public class TicketCompletionApplication {

    public static void main(String[] args) {
        SpringApplication.run(TicketCompletionApplication.class, args);
    }
}
