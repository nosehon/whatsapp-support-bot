require "json"
require "net/http"
require "securerandom"
require "uri"

module Rag
  class Client
    class Error < StandardError; end

    def query(question:, history:)
      uri = URI.join(ENV.fetch("RAG_BASE_URL", "http://127.0.0.1:8000/"), "query")
      request = Net::HTTP::Post.new(uri)
      request["X-RAG-Shared-Secret"] = ENV.fetch("RAG_SHARED_SECRET")
      request["Content-Type"] = "application/json"
      request.body = JSON.generate(
        request_id: SecureRandom.uuid,
        question: question,
        history: history.last(8),
        top_k: Integer(ENV.fetch("RAG_TOP_K", "5"))
      )
      response = Net::HTTP.start(
        uri.host,
        uri.port,
        use_ssl: uri.scheme == "https",
        open_timeout: 2,
        read_timeout: ENV["BOT_MODE"] == "n8n_ollama" ? 120 : 20
      ) { |http| http.request(request) }
      raise Error, "Answer service returned #{response.code}" unless response.is_a?(Net::HTTPSuccess)

      payload = JSON.parse(response.body)
      validate_response!(payload)
      payload
    rescue Net::OpenTimeout, Net::ReadTimeout, SocketError, SystemCallError, IOError, JSON::ParserError, KeyError, ArgumentError => error
      raise Error, error.class.name
    end

    private

    def validate_response!(payload)
      unless payload.is_a?(Hash) && %w[answered insufficient].include?(payload["status"]) &&
          payload["answer"].is_a?(String) && payload["sources"].is_a?(Array)
        raise Error, "Answer service response did not match the contract"
      end
      if payload["status"] == "answered" && payload["answer"].blank?
        raise Error, "Answered response has no answer"
      end
      payload["sources"].each do |source|
        unless source.is_a?(Hash) && source["source"].is_a?(String) &&
            (source["page"].nil? || source["page"].is_a?(Integer))
          raise Error, "Answer service source did not match the contract"
        end
      end
    end
  end
end
