class Conversation < ApplicationRecord
  has_many :messages, dependent: :destroy

  STATUSES = %w[bot human_support closed].freeze

  validates :provider, :session_name, :chat_id, presence: true
  validates :chat_id, uniqueness: { scope: %i[provider session_name] }
  validates :status, inclusion: { in: STATUSES }
  validates :consecutive_fallbacks, numericality: { only_integer: true, greater_than_or_equal_to: 0 }
end
