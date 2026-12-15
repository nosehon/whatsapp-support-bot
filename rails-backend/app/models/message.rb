class Message < ApplicationRecord
  belongs_to :conversation
  belongs_to :reply_to, class_name: "Message", optional: true
  has_one :reply, class_name: "Message", foreign_key: :reply_to_id, dependent: :destroy

  DIRECTIONS = %w[inbound outbound].freeze
  PROCESSING_STATUSES = %w[pending replied skipped rate_limited].freeze
  DELIVERY_STATUSES = %w[not_applicable queued sent failed delivery_unknown].freeze

  validates :direction, inclusion: { in: DIRECTIONS }
  validates :processing_status, inclusion: { in: PROCESSING_STATUSES }
  validates :delivery_status, inclusion: { in: DELIVERY_STATUSES }
  validates :provider_event_id, uniqueness: true, allow_nil: true
  validates :reply_to_id, uniqueness: true, allow_nil: true
  validates :body, presence: true
  validate :reply_must_link_to_inbound_message

  private

  def reply_must_link_to_inbound_message
    return if reply_to.nil?
    return if reply_to.direction == "inbound" && reply_to.conversation_id == conversation_id && direction == "outbound"

    errors.add(:reply_to, "must reference an inbound message in the same conversation")
  end

  def inbound?
    direction == "inbound"
  end

  def outbound?
    direction == "outbound"
  end
end
