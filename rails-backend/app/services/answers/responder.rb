module Answers
  class Responder
    def self.local_answer(inbound, settings)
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

      nil
    end

    def self.call(conversation, inbound, settings)
      answer = local_answer(inbound, settings)
      return answer if answer
      if block_given?
        response = yield if settings.ai_enabled
        return from_rag(response, settings)
      end
      if settings.ai_enabled
        response = Rag::Client.new.query(
          question: inbound.body,
          history: recent_history(conversation, inbound)
        )
      end
      from_rag(response, settings)
    rescue Rag::Client::Error => error
      Rails.logger.warn("Answer service unavailable: #{error.class.name}")
      { text: settings.fallback_text, source: "fallback", metadata: {}, fallback: true }
    end

    def self.from_rag(response, settings)
      if response && response["status"] == "answered" && response["answer"].is_a?(String) && response["answer"].present?
        return { text: response["answer"].first(10000), source: "rag", metadata: { "sources" => response["sources"] }, fallback: false }
      end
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

  end
end
