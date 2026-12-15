FROM ruby:3.4.9-slim

ENV BUNDLE_PATH=/usr/local/bundle \
    BUNDLE_DEPLOYMENT=1 \
    RAILS_ENV=development

RUN apt-get update -qq \
    && apt-get install --no-install-recommends -y build-essential default-libmysqlclient-dev default-mysql-client libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY Gemfile Gemfile.lock ./
RUN bundle install
COPY . .

EXPOSE 3000
CMD ["bundle", "exec", "rails", "server", "-b", "0.0.0.0", "-p", "3000"]
