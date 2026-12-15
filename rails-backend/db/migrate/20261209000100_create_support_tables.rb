class CreateSupportTables < ActiveRecord::Migration[8.1]
  def change
    create_table :conversations do |t|
      t.string :provider, null: false, default: "waha"
      t.string :session_name, null: false, default: "default"
      t.string :chat_id, null: false
      t.string :status, null: false, default: "bot"
      t.integer :consecutive_fallbacks, null: false, default: 0
      t.timestamps
      t.index %i[provider session_name chat_id], unique: true, name: "index_conversations_on_provider_session_chat"
    end

    create_table :messages do |t|
      t.references :conversation, null: false, foreign_key: { on_delete: :cascade }
      t.string :direction, null: false
      t.string :provider_event_id
      t.text :body, null: false
      t.string :processing_status, null: false, default: "pending"
      t.string :delivery_status, null: false, default: "not_applicable"
      t.bigint :reply_to_id
      t.string :answer_source
      t.json :metadata, null: false
      t.timestamps
      t.index :provider_event_id, unique: true
      t.index :reply_to_id, unique: true
      t.index %i[conversation_id direction processing_status created_at], name: "index_messages_for_conversation_queue"
      t.foreign_key :messages, column: :reply_to_id, on_delete: :cascade
    end

    create_table :business_faqs do |t|
      t.text :question, null: false
      t.string :normalized_question, limit: 512, null: false
      t.text :answer, null: false
      t.boolean :active, null: false, default: true
      t.timestamps
      t.index :normalized_question, unique: true
      t.index :active
    end

    create_table :business_facts do |t|
      t.string :key, null: false
      t.text :value, null: false
      t.text :aliases, null: false
      t.boolean :active, null: false, default: true
      t.timestamps
      t.index :key, unique: true
      t.index :active
    end

    create_table :bot_settings do |t|
      t.boolean :bot_enabled, null: false, default: false
      t.boolean :ai_enabled, null: false, default: true
      t.text :fallback_text, null: false
      t.text :handoff_text, null: false
      t.text :handoff_keywords, null: false
      t.integer :fallback_handoff_limit, null: false, default: 3
      t.integer :retention_days, null: false, default: 90
      t.timestamps
    end
  end
end
