class BusinessFaq < ApplicationRecord
  before_validation :set_normalized_question

  validates :question, :normalized_question, :answer, presence: true
  validates :normalized_question, length: { maximum: 512 }
  validates :normalized_question, uniqueness: true

  def self.normalize(value)
    I18n.transliterate(value.to_s)
      .downcase
      .gsub(/[[:punct:]]+/, " ")
      .squish
  end

  private

  def set_normalized_question
    self.normalized_question = self.class.normalize(question)
  end
end
