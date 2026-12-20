class DeliverMessageJob < ApplicationJob
  queue_as :delivery
  MAX_ATTEMPTS = 5

  def perform(message_id)
    message = Message.includes(:conversation).find_by(id: message_id)
    return unless message && message.direction == "outbound"
    return unless message.delivery_status == "queued"

    deferred = false
    conversation = message.conversation
    conversation.with_lock do
      message.reload
      next unless message.delivery_status == "queued"

      earlier_queued_reply = conversation.messages
        .where(direction: "outbound", delivery_status: "queued")
        .where("id < ?", message.id)
        .exists?

      if earlier_queued_reply
        deferred = true
        next
      end

      Waha::Client.new.send_text(
        session: conversation.session_name,
        chat_id: conversation.chat_id,
        text: message.body
      )
      message.update!(delivery_status: "sent")
    end

    retry_job(wait: 1.second) if deferred && ENV["BOT_MODE"] != "n8n_ollama"
  rescue Waha::Client::ConnectionError => error
    if ENV["BOT_MODE"] == "n8n_ollama"
      message.with_lock do
        attempts = message.metadata.fetch("connection_attempts", 0) + 1
        message.update!(metadata: message.metadata.merge("connection_attempts" => attempts),
          delivery_status: attempts >= MAX_ATTEMPTS ? "failed" : "queued")
      end
    elsif executions < MAX_ATTEMPTS
      retry_job(wait: [2**executions, 60].min.seconds)
    else
      message&.update!(delivery_status: "failed")
      Rails.logger.error("WAHA delivery connection failed after retries: #{error.class.name}")
    end
  rescue Waha::Client::DeliveryUnknownError => error
    message&.update!(delivery_status: "delivery_unknown")
    Rails.logger.error("WAHA delivery outcome unknown: #{error.class.name}")
  rescue Waha::Client::RejectedError => error
    message&.update!(delivery_status: "failed")
    Rails.logger.error("WAHA rejected an outgoing message: #{error.class.name}")
  end
end
