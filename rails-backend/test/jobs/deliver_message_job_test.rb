require "test_helper"

class DeliverMessageJobTest < ActiveJob::TestCase
  include ActiveJob::TestHelper

  test "defers a reply while an earlier reply is still queued" do
    conversation = Conversation.create!(
      provider: "waha",
      session_name: "default",
      chat_id: "REDACTED_CHAT_ID@lid"
    )
    earlier = conversation.messages.create!(
      direction: "outbound",
      body: "First reply",
      processing_status: "replied",
      delivery_status: "queued",
      metadata: {}
    )
    later = conversation.messages.create!(
      direction: "outbound",
      body: "Second reply",
      processing_status: "replied",
      delivery_status: "queued",
      metadata: {}
    )

    assert_enqueued_with(job: DeliverMessageJob, args: [later.id]) do
      DeliverMessageJob.perform_now(later.id)
    end

    assert_equal "queued", earlier.reload.delivery_status
    assert_equal "queued", later.reload.delivery_status
  end
end
