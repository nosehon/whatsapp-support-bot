namespace :bot do
  desc "Resume persisted messages after switching back to the Rails worker"
  task resume_pending: :environment do
    pending = Message.where(direction: "inbound", processing_status: "pending")
    pending.group(:conversation_id).minimum(:id).each_value { |id| ProcessInboundMessageJob.perform_later(id) }
    Message.where(direction: "outbound", delivery_status: "queued").find_each do |reply|
      DeliverMessageJob.perform_later(reply.id)
    end
  end

  desc "Enable automated replies"
  task enable: :environment do
    BotSetting.current.update!(bot_enabled: true)
    puts "Automated replies enabled"
  end

  desc "Disable automated replies"
  task disable: :environment do
    BotSetting.current.update!(bot_enabled: false)
    puts "Automated replies disabled"
  end
end

namespace :conversations do
  desc "Set a conversation to human support (CHAT_ID=...)"
  task handoff: :environment do
    chat_id = ENV.fetch("CHAT_ID")
    Conversation.find_by!(provider: "waha", chat_id: chat_id).update!(status: "human_support")
    puts "Conversation moved to human support"
  end

  desc "Resume automated replies for a conversation (CHAT_ID=...)"
  task resume: :environment do
    chat_id = ENV.fetch("CHAT_ID")
    Conversation.find_by!(provider: "waha", chat_id: chat_id).update!(status: "bot")
    puts "Conversation returned to bot handling"
  end
end

namespace :retention do
  desc "Delete messages older than the configured retention period"
  task delete_old_messages: :environment do
    cutoff = BotSetting.current.retention_days.days.ago
    deleted = Message.where("created_at < ?", cutoff).delete_all
    puts "Deleted #{deleted} old message(s)"
  end
end
