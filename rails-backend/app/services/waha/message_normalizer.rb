module Waha
  class MessageNormalizer
    class InvalidEvent < StandardError; end

    def self.call(event)
      payload = event["payload"]
      raise InvalidEvent unless payload.is_a?(Hash)
      return nil if payload["fromMe"] == true

      chat_id = payload["chatId"] || payload["from"]
      raise InvalidEvent unless chat_id.is_a?(String) && !chat_id.empty?
      return nil if chat_id == "status@broadcast" || chat_id.end_with?("@g.us", "@newsletter")
      return nil if payload["hasMedia"] == true
      return nil if payload["type"].present? && !%w[chat text].include?(payload["type"])

      body = payload["body"]
      external_id = payload["id"]
      raise InvalidEvent unless body.is_a?(String) && body.present? && body.length <= 4096
      raise InvalidEvent unless external_id.is_a?(String) && external_id.present? && external_id.length <= 255

      session = event["session"] || "default"
      raise InvalidEvent unless session.is_a?(String) && session.length <= 64

      {
        chat_id: chat_id,
        external_id: external_id,
        session: session,
        text: body,
        timestamp: payload["timestamp"]
      }
    end
  end
end
