require "test_helper"

class ProcessInboundMessageJobTest < ActiveJob::TestCase
  include ActiveJob::TestHelper

  setup do
    BotSetting.current.update!(bot_enabled: true, ai_enabled: false, fallback_handoff_limit: 3)
    clear_enqueued_jobs
  end

  test "an exact FAQ reply is persisted once and linked to its inbound message" do
    faq = BusinessFaq.create!(question: "¿Cuál es el horario?", answer: "De 9 a 5")
    inbound = create_inbound("¿Cual es el horario?")

    assert_enqueued_with(job: DeliverMessageJob) do
      ProcessInboundMessageJob.perform_now(inbound.id)
    end

    inbound.reload
    reply = inbound.reply
    assert_equal "replied", inbound.processing_status
    assert_equal "De 9 a 5", reply.body
    assert_equal inbound.id, reply.reply_to_id
    assert_equal "faq", reply.answer_source
    assert_equal 0, inbound.conversation.reload.consecutive_fallbacks
    assert_equal faq.id, BusinessFaq.first.id
  end

  test "the configured fallback limit moves a conversation into human support" do
    setting = BotSetting.current
    setting.update!(fallback_handoff_limit: 1)
    inbound = create_inbound("A question without a configured answer")

    ProcessInboundMessageJob.perform_now(inbound.id)

    assert_equal "human_support", inbound.conversation.reload.status
    assert_equal 1, inbound.conversation.consecutive_fallbacks
    assert_equal setting.handoff_text, inbound.reply.body
    assert_equal true, inbound.reply.metadata["fallback_limit_reached"]
  end

  test "disabled bot suppresses a reply" do
    BotSetting.current.update!(bot_enabled: false)
    inbound = create_inbound("¿Cuál es el horario?")

    ProcessInboundMessageJob.perform_now(inbound.id)

    assert_equal "skipped", inbound.reload.processing_status
    assert_nil inbound.reply
  end

  private

  def create_inbound(body)
    conversation = Conversation.create!(
      provider: "waha",
      session_name: "default",
      chat_id: "REDACTED_CHAT_ID@lid",
      status: "bot"
    )
    conversation.messages.create!(
      direction: "inbound",
      provider_event_id: SecureRandom.uuid,
      body: body,
      processing_status: "pending",
      delivery_status: "not_applicable",
      metadata: {}
    )
  end
end
