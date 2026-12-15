package com.sysops.ticketing.notification;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Email delivery stub: the message is logged, never sent. */
@Component
public class EmailStub {

    private static final Logger log = LoggerFactory.getLogger(EmailStub.class);

    public void send(String to, String subject, String body) {
        log.info("EMAIL (stub) to={} subject=\"{}\" body=\"{}\"", to, subject, body);
    }
}
