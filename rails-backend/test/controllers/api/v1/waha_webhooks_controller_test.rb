require "test_helper"
require "openssl"

module Api
  module V1
    class WahaWebhooksControllerTest < ActionDispatch::IntegrationTest
      include ActiveJob::TestHelper

      setup do
        ENV["WAHA_WEBHOOK_SECRET"] = "test-webhook-secret"
        Rails.cache.clear
        BotSetting.current.update!(bot_enabled: true)
      end

      teardown do
        ENV.delete("WAHA_WEBHOOK_SECRET")
        ENV.delete("RATE_LIMIT_COUNT")
      end

      test "rejects missing and invalid signatures before persisting" do
        body = text_event.to_json
        post "/api/v1/waha/webhook", params: body, headers: { "CONTENT_TYPE" => "application/json" }
        assert_response :unauthorized
        assert_equal 0, Message.count

        post "/api/v1/waha/webhook", params: body, headers: signature_headers("invalid", body)
        assert_response :unauthorized
        assert_equal 0, Message.count
      end

      test "accepts a signed private text event once and deduplicates retries" do
        body = text_event.to_json
        assert_enqueued_with(job: ProcessInboundMessageJob) do
          post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
        end
        assert_response :success
        assert_equal "created", response.parsed_body.fetch("status")
        assert_equal 1, Message.count
        assert_equal "REDACTED_CHAT_ID@lid", Conversation.first.chat_id

        assert_no_enqueued_jobs(only: ProcessInboundMessageJob) do
          post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
        end
        assert_response :success
        assert_equal "duplicate", response.parsed_body.fetch("status")
        assert_equal 1, Message.count
      end

      test "acknowledges group, own, and media events without storing messages" do
        %w[group own media].each do |name|
          body = Rails.root.join("test/fixtures/files/waha/#{name}.json").read
          post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
          assert_response :success
          assert_equal "ignored", response.parsed_body.fetch("status")
        end
        assert_equal 0, Message.count
      end

      test "rejects malformed authenticated JSON" do
        body = "{"
        post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
        assert_response :unprocessable_entity
        assert_equal 0, Message.count
      end

      test "rate limits a conversation before enqueueing answer work" do
        ENV["RATE_LIMIT_COUNT"] = "1"
        first = text_event
        second = text_event.deep_dup
        second["payload"]["id"] = "false_SECOND_REDACTED_MESSAGE_ID@lid"
        [first, second].each_with_index do |event, index|
          body = event.to_json
          if index.zero?
            assert_enqueued_with(job: ProcessInboundMessageJob) do
              post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
            end
          else
            assert_no_enqueued_jobs(only: ProcessInboundMessageJob) do
              post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
            end
          end
          assert_response :success
        end
        assert_equal %w[pending rate_limited], Message.order(:id).pluck(:processing_status)
      end

      test "records eligible inbound messages without scheduling replies while bot is disabled" do
        BotSetting.current.update!(bot_enabled: false)
        body = text_event.to_json

        assert_no_enqueued_jobs(only: ProcessInboundMessageJob) do
          post "/api/v1/waha/webhook", params: body, headers: signature_headers(signature(body), body)
        end

        assert_response :success
        assert_equal "skipped", Message.first.processing_status
      end

      private

      def text_event
        JSON.parse(Rails.root.join("test/fixtures/files/waha/text.json").read)
      end

      def signature(body)
        OpenSSL::HMAC.hexdigest("SHA512", ENV.fetch("WAHA_WEBHOOK_SECRET"), body)
      end

      def signature_headers(value, body)
        {
          "CONTENT_TYPE" => "application/json",
          "X-Webhook-Hmac" => value,
          "X-Webhook-Hmac-Algorithm" => "sha512"
        }
      end
    end
  end
end
