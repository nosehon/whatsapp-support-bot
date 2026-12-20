class BusinessFact < ApplicationRecord
  validates :key, :value, presence: true
  validates :key, uniqueness: true

  def normalized_aliases
    aliases.to_s.lines.map { |item| BusinessFaq.normalize(item) }.reject(&:blank?)
  end

  def self.lookup(question)
    normalized = BusinessFaq.normalize(question)
    where(active: true).find_each.find do |fact|
      fact.normalized_aliases.include?(normalized)
    end
  end
end
