package com.sysops.ticketing.notification;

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

/** Broker wiring for the expert.assigned consumer. Boot's auto-configured RabbitTemplate is kept. */
@Configuration
public class RabbitConfig {

    static final String SERVICE_NAME = "notification-service";

    @Bean
    public Declarables sagaTopology() {
        TopicExchange exchange = new TopicExchange(Broker.EXCHANGE, true, false);
        Queue expertAssigned = new Queue(Broker.EXPERT_ASSIGNED, true);
        Binding binding = BindingBuilder.bind(expertAssigned).to(exchange).with(Broker.EXPERT_ASSIGNED);
        return new Declarables(exchange, expertAssigned, binding);
    }

    @Bean
    public MessageConverter jsonMessageConverter() {
        return new JacksonJsonMessageConverter();
    }

    @Bean
    public ConnectionNameStrategy connectionNameStrategy() {
        return connectionFactory -> SERVICE_NAME;
    }

    @Bean
    public SimpleRabbitListenerContainerFactory rabbitListenerContainerFactory(
            SimpleRabbitListenerContainerFactoryConfigurer configurer, ConnectionFactory connectionFactory) {
        SimpleRabbitListenerContainerFactory factory = new SimpleRabbitListenerContainerFactory();
        configurer.configure(factory, connectionFactory);
        factory.setConsumerTagStrategy(queue -> SERVICE_NAME + "." + queue);
        return factory;
    }
}
