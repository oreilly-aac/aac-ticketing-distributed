package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Broker;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.Declarables;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.config.SimpleRabbitListenerContainerFactory;
import org.springframework.amqp.rabbit.connection.ConnectionFactory;
import org.springframework.amqp.rabbit.connection.ConnectionNameStrategy;
import org.springframework.amqp.support.converter.JacksonJsonMessageConverter;
import org.springframework.amqp.support.converter.MessageConverter;
import org.springframework.boot.amqp.autoconfigure.SimpleRabbitListenerContainerFactoryConfigurer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * Broker wiring. Only a MessageConverter is declared here, never a RabbitTemplate: Boot's
 * auto-configured template is the one that carries the ObservationRegistry, so publishes made
 * from inside a listener continue the incoming trace instead of starting a new one.
 */
@Configuration
public class RabbitConfig {

    static final String SERVICE_NAME = "assignment-service";

    @Bean
    public Declarables sagaTopology() {
        TopicExchange exchange = new TopicExchange(Broker.EXCHANGE, true, false);
        Queue ticketCreated = new Queue(Broker.TICKET_CREATED, true);
        Queue expertAssigned = new Queue(Broker.EXPERT_ASSIGNED, true);
        Binding createdBinding = BindingBuilder.bind(ticketCreated).to(exchange).with(Broker.TICKET_CREATED);
        Binding assignedBinding = BindingBuilder.bind(expertAssigned).to(exchange).with(Broker.EXPERT_ASSIGNED);
        return new Declarables(exchange, ticketCreated, expertAssigned, createdBinding, assignedBinding);
    }

    @Bean
    public MessageConverter jsonMessageConverter() {
        return new JacksonJsonMessageConverter();
    }

    /** Names the broker connection after the service so the fitness tools can attribute it. */
    @Bean
    public ConnectionNameStrategy connectionNameStrategy() {
        return connectionFactory -> SERVICE_NAME;
    }

    /**
     * Same as Boot's default factory (the configurer applies observation-enabled and the
     * converter) plus a consumer tag that names this service, so the broker's consumer list
     * reads as an edge: queue -> consuming service.
     */
    @Bean
    public SimpleRabbitListenerContainerFactory rabbitListenerContainerFactory(
            SimpleRabbitListenerContainerFactoryConfigurer configurer, ConnectionFactory connectionFactory) {
        SimpleRabbitListenerContainerFactory factory = new SimpleRabbitListenerContainerFactory();
        configurer.configure(factory, connectionFactory);
        factory.setConsumerTagStrategy(queue -> SERVICE_NAME + "." + queue);
        return factory;
    }
}
