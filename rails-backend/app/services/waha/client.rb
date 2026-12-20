require "json"
require "net/http"
require "uri"

module Waha
  class Client
    class ConnectionError < StandardError; end
    class DeliveryUnknownError < StandardError; end
    class RejectedError < StandardError; end

    def initialize(http: Net::HTTP)
      @http = http
    end

    def send_text(session:, chat_id:, text:)
      base_url = ENV.fetch("WAHA_BASE_URL", "http://127.0.0.1:3001")
      api_key = ENV.fetch("WAHA_API_KEY")
      uri = URI.join(base_url.end_with?("/") ? base_url : "#{base_url}/", "api/sendText")
      request = Net::HTTP::Post.new(uri)
      request["X-Api-Key"] = api_key
      request["Content-Type"] = "application/json"
      request.body = JSON.generate(session: session, chatId: chat_id, text: text, linkPreview: false)

      response = @http.start(
        uri.host,
        uri.port,
        use_ssl: uri.scheme == "https",
        open_timeout: 2,
        read_timeout: 20
      ) { |http| http.request(request) }

      case response
      when Net::HTTPSuccess
        true
      when Net::HTTPClientError
        raise RejectedError, "WAHA returned #{response.code}"
      else
        raise DeliveryUnknownError, "WAHA returned #{response.code} after send request"
      end
    rescue Net::OpenTimeout, SocketError, Errno::ECONNREFUSED, Errno::EHOSTUNREACH => error
      raise ConnectionError, error.class.name
    rescue Net::ReadTimeout, EOFError, IOError => error
      raise DeliveryUnknownError, error.class.name
    rescue Errno::ECONNRESET, Errno::EPIPE => error
      raise DeliveryUnknownError, error.class.name
    end
  end
end
