class BotSetting < ApplicationRecord
  validates :fallback_handoff_limit, numericality: { only_integer: true, greater_than: 0 }
  validates :retention_days, numericality: { only_integer: true, greater_than: 0 }

  FALLBACK_TEXT = "No tengo información suficiente para responder con seguridad. Te comunicaré con una persona si necesitas más ayuda."
  HANDOFF_TEXT = "Entendido. Voy a comunicarte con una persona del equipo de atención."
  DEFAULT_HANDOFF_KEYWORDS = "human\nagente\npersona\nasesor\nrepresentante\noperator"

  def self.current
    first_or_create!(id: 1) do |setting|
      setting.fallback_text = FALLBACK_TEXT
      setting.handoff_text = HANDOFF_TEXT
      setting.handoff_keywords = DEFAULT_HANDOFF_KEYWORDS
      setting.bot_enabled = false
      setting.ai_enabled = true
      setting.fallback_handoff_limit = Integer(ENV.fetch("HANDOFF_FALLBACK_LIMIT", "3"), exception: false) || 3
      setting.retention_days = 90
    end
  end

  def normalized_handoff_keywords
    handoff_keywords.to_s.lines.map { |item| BusinessFaq.normalize(item) }.reject(&:blank?)
  end
end
