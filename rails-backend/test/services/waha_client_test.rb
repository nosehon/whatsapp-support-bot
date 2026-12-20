require "test_helper"

class WahaClientTest < ActiveSupport::TestCase
  setup do
    ENV["WAHA_API_KEY"] = "test-api-key"
  end

  teardown do
    ENV.delete("WAHA_API_KEY")
  end

  test "sends the original WAHA chat id and API key" do
    response = Net::HTTPOK.new("1.1", "200", "OK")
    fake_http = Object.new
    captured_request = nil
    fake_http.define_singleton_method(:request) do |request|
      captured_request = request
      response
    end
    starter = lambda do |_host, _port, **_options, &block|
      block.call(fake_http)
    end

    with_http(starter) do |client|
      client.send_text(
        session: "default",
        chat_id: "REDACTED_CHAT_ID@lid",
        text: "Test reply"
      )
    end

    assert_equal "test-api-key", captured_request["X-Api-Key"]
    payload = JSON.parse(captured_request.body)
    assert_equal "REDACTED_CHAT_ID@lid", payload.fetch("chatId")
    assert_equal "Test reply", payload.fetch("text")
  end

  test "classifies a read timeout as an uncertain delivery" do
    fake_http = Object.new
    fake_http.define_singleton_method(:request) { |_request| raise Net::ReadTimeout }
    starter = lambda do |_host, _port, **_options, &block|
      block.call(fake_http)
    end

    with_http(starter) do |client|
      assert_raises(Waha::Client::DeliveryUnknownError) do
        client.send_text(
          session: "default",
          chat_id: "REDACTED_CHAT_ID@lid",
          text: "Test reply"
        )
      end
    end
  end

  test "classifies a connection refusal as retryable before delivery" do
    with_http(->(*) { raise Errno::ECONNREFUSED }) do |client|
      assert_raises(Waha::Client::ConnectionError) do
        client.send_text(
          session: "default",
          chat_id: "REDACTED_CHAT_ID@lid",
          text: "Test reply"
        )
      end
    end
  end
  private

  def with_http(starter)
    http = Object.new
    http.define_singleton_method(:start, &starter)
    yield Waha::Client.new(http: http)
  end
end
