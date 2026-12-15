module Answers
  class Responder
    def self.call(conversation, inbound, settings)
      normalized = BusinessFaq.normalize(inbound.body)
      if settings.normalized_handoff_keywords.any? { |keyword| normalized.include?(keyword) }
        return { text: settings.handoff_text, source: "handoff", metadata: {}, handoff: true, fallback: false }
      end

      faq = BusinessFaq.find_by(normalized_question: normalized, active: true)
      if faq
        return { text: faq.answer, source: "faq", metadata: {}, fallback: false }
      end

      fact = BusinessFact.lookup(inbound.body)
      if fact
        return { text: fact.value, source: "business_fact", metadata: { "fact_key" => fact.key }, fallback: false }
      end

      if settings.ai_enabled
        response = Rag::Client.new.query(
          question: inbound.body,
          history: recent_history(conversation, inbound)
        )
        if response["status"] == "answered"
          return {
            text: response["answer"],
            source: "rag",
            metadata: { "sources" => response["sources"] },
            fallback: false
          }
        end
      end

      { text: settings.fallback_text, source: "fallback", metadata: {}, fallback: true }
    rescue Rag::Client::Error => error
      Rails.logger.warn("Answer service unavailable: #{error.class.name}")
      { text: settings.fallback_text, source: "fallback", metadata: {}, fallback: true }
    end

    def self.recent_history(conversation, current_message)
      conversation.messages
        .where("id < ?", current_message.id)
        .order(id: :desc)
        .limit(8)
        .to_a
        .reverse
        .filter_map do |message|
          role = message.direction == "inbound" ? "user" : "assistant"
          { role: role, content: message.body.to_s.first(1500) }
        end
    end
    private_class_method :recent_history
  end
end
