require "test_helper"

class FlowControllerTest < ActionDispatch::IntegrationTest
  test "n8n reserves the answer path without enqueuing jobs and ignores repeated completion" do
    original = ENV.to_h.slice("BOT_MODE", "FLOW_TOKEN")
    ENV.update("BOT_MODE" => "n8n_ollama", "FLOW_TOKEN" => "test-only")
    post "/internal/flow/next"
    assert_response :unauthorized
    BotSetting.current.update!(bot_enabled: true)
    chat = Conversation.create!(chat_id: "test@lid")
    message = chat.messages.create!(direction: "inbound", body: "¿Dónde están?", metadata: {})
    headers = { "X-Flow-Token" => "test-only" }
    post "/internal/flow/next", headers: headers
    assert_equal true, response.parsed_body["needs_ai"]
    2.times do
      post "/internal/flow/process", headers: headers, as: :json,
        params: { id: message.id, answer: { status: "answered", answer: "En Lima", sources: [] } }
      assert_response :success
    end
    assert_equal ["En Lima"], chat.messages.where(direction: "outbound").pluck(:body)
  ensure
    %w[BOT_MODE FLOW_TOKEN].each { |key| ENV[key] = original[key] }
  end
end
