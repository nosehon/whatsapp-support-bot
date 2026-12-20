require "json"
require "openssl"

module Api
  module V1
    class WahaWebhooksController < ActionController::API
      def create
        raw_body = request.raw_post
        return head :unauthorized unless valid_signature?(raw_body)

        event = JSON.parse(raw_body)
        unless event.is_a?(Hash) && event["event"].is_a?(String) && event["event"].present?
          return render(json: { error: "invalid event" }, status: :unprocessable_entity)
        end
        return render(json: { status: "ignored" }, status: :ok) unless event["event"] == "message"

        payload = event["payload"]
        return render(json: { error: "invalid event" }, status: :unprocessable_entity) unless payload.is_a?(Hash)

        normalized = Waha::MessageNormalizer.call(event)
        return render(json: { status: "ignored" }, status: :ok) if normalized.nil?

        message, created = persist_inbound(normalized)
        ProcessInboundMessageJob.perform_later(message.id) if created && message.processing_status == "pending" && ENV["BOT_MODE"] != "n8n_ollama"

        render json: { status: created ? "created" : "duplicate" }
      rescue JSON::ParserError, EncodingError
        render json: { error: "invalid JSON" }, status: :unprocessable_entity
      rescue Waha::MessageNormalizer::InvalidEvent
        render json: { error: "invalid event" }, status: :unprocessable_entity
      rescue ActiveRecord::RecordNotUnique
        render json: { status: "duplicate" }, status: :ok
      rescue ActiveRecord::RecordInvalid => error
        if error.record.is_a?(Message) && error.record.errors.of_kind?(:provider_event_id, :taken)
          return render json: { status: "duplicate" }, status: :ok
        end
        Rails.logger.warn("WAHA event rejected: #{error.class.name}")
        render json: { error: "invalid event" }, status: :unprocessable_entity
      end

      private

      def valid_signature?(raw_body)
        secret = ENV["WAHA_WEBHOOK_SECRET"].to_s
        signature = request.headers["X-Webhook-Hmac"].to_s.downcase
        algorithm = request.headers["X-Webhook-Hmac-Algorithm"].to_s.downcase
        return false if secret.empty? || algorithm != "sha512" || signature !~ /\A[0-9a-f]{128}\z/

        expected = OpenSSL::HMAC.hexdigest("SHA512", secret, raw_body)
        ActiveSupport::SecurityUtils.secure_compare(expected, signature)
      end

      def persist_inbound(event)
        created = false
        message = nil
        Message.transaction do
          conversation = Conversation.find_or_create_by!(
            provider: "waha",
            session_name: event.fetch(:session),
            chat_id: event.fetch(:chat_id)
          )
          message = conversation.messages.create!(
            direction: "inbound",
            provider_event_id: event.fetch(:external_id),
            body: event.fetch(:text),
            processing_status: "pending",
            metadata: { "timestamp" => event[:timestamp] }
          )
          created = true

          settings = BotSetting.current
          unless settings.bot_enabled && conversation.status == "bot"
            message.update!(processing_status: "skipped")
          end

          if message.processing_status == "pending" && !within_rate_limit?(conversation.id)
            message.update!(processing_status: "rate_limited")
          end
        end
        [message, created]
      end

      def within_rate_limit?(conversation_id)
        limit = Integer(ENV.fetch("RATE_LIMIT_COUNT", "20"))
        window = Integer(ENV.fetch("RATE_LIMIT_WINDOW_SECONDS", "60"))
        count = Rails.cache.increment("waha:rate:#{conversation_id}", 1, expires_in: window.seconds)
        count <= limit
      rescue ArgumentError
        true
      end
    end
  end
end
