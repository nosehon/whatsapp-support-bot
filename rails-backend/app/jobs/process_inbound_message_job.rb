class ProcessInboundMessageJob < ApplicationJob
  queue_as :default

  def perform(message_id)
    seed = Message.find_by(id: message_id)
    return unless seed

    conversation = seed.conversation
    outgoing_ids = []

    conversation.with_lock do
      pending = conversation.messages
        .where(direction: "inbound", processing_status: "pending")
        .order(:id)

      pending.each do |inbound|
        next if inbound.reply.present?

        settings = BotSetting.current
        unless settings.bot_enabled && conversation.status == "bot"
          inbound.update!(processing_status: "skipped")
          next
        end

        result = Answers::Responder.call(conversation, inbound, settings)
        if result.fetch(:handoff, false)
          conversation.update!(status: "human_support")
          result = { text: settings.handoff_text, source: "handoff", metadata: {}, fallback: false }
        elsif result.fetch(:fallback, false)
          count = conversation.consecutive_fallbacks + 1
          updates = { consecutive_fallbacks: count }
          if count >= settings.fallback_handoff_limit
            updates[:status] = "human_support"
            result = {
              text: settings.handoff_text,
              source: "handoff",
              metadata: { "fallback_limit_reached" => true },
              fallback: true
            }
          end
          conversation.update!(updates)
        else
          conversation.update!(consecutive_fallbacks: 0)
        end

        outgoing = conversation.messages.create!(
          direction: "outbound",
          body: result.fetch(:text),
          reply_to: inbound,
          answer_source: result.fetch(:source),
          metadata: result.fetch(:metadata, {}),
          processing_status: "replied",
          delivery_status: "queued"
        )
        inbound.update!(processing_status: "replied")
        outgoing_ids << outgoing.id
      end
    end

    outgoing_ids.each { |id| DeliverMessageJob.perform_later(id) }
  rescue ActiveRecord::RecordNotFound
    Rails.logger.info("Inbound support job skipped because its message was removed")
  end
end
